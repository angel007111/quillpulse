"use strict";

const fs = require("node:fs");
const path = require("node:path");
const readline = require("node:readline");
const { gunzipSync } = require("node:zlib");

const assets = process.argv[2] || path.join(__dirname, "assets");
const asset = name => fs.readFileSync(path.join(assets, name));
const decoder = new TextDecoder();
const englishUI = process.argv[3] === "en";
const message = (ru, en) => englishUI ? en : ru;
const maxSamples = 120 * 16000;

function formatWords(words) {
    return words.map((word, index) => (index && !word.join ? " " : "") + word.text).join("").trim();
}

function openModel(modelPath) {
    const relaxed = asset("tinyasr-relaxed.wasm");
    const binary = WebAssembly.validate(relaxed) ? relaxed : asset("tinyasr.wasm");
    const { exports: wasm } = new WebAssembly.Instance(new WebAssembly.Module(binary), {
        env: { now: () => performance.now() / 1000 },
    });

    function withBuffer(length, use) {
        const pointer = wasm.tinyasr_alloc(length);
        if (!pointer) throw new Error(message("TinyASR: не удалось выделить память", "TinyASR: could not allocate memory"));
        try {
            return use(pointer);
        } finally {
            wasm.tinyasr_dealloc(pointer, length);
        }
    }

    function withBytes(bytes, use) {
        return withBuffer(bytes.length, pointer => {
            new Uint8Array(wasm.memory.buffer).set(bytes, pointer);
            return use(pointer, bytes.length);
        });
    }

    function readString(pointer) {
        const view = new Uint8Array(wasm.memory.buffer);
        const end = view.indexOf(0, pointer);
        if (end < 0) throw new Error(message("TinyASR: неполный ответ движка", "TinyASR: incomplete engine response"));
        return decoder.decode(view.subarray(pointer, end));
    }

    function checked(start) {
        return withBuffer(512, error => {
            new Uint8Array(wasm.memory.buffer)[error] = 0;
            const handle = start(error, 512);
            if (!handle) throw new Error(readString(error) || message("TinyASR: ошибка движка", "TinyASR: engine error"));
            return handle;
        });
    }

    const model = withBytes(gunzipSync(fs.readFileSync(modelPath)), (asr, asrLength) =>
        withBytes(gunzipSync(asset("silero_vad.onnx.gz")), (vad, vadLength) =>
            checked((error, size) => wasm.tinyasr_load(asr, asrLength, vad, vadLength, error, size))
        )
    );

    function withPcm(pcm, push) {
        if (pcm.length % 2 !== 0 || pcm.length > maxSamples * 2) {
            throw new Error(message("Ожидается монофонический PCM 16 бит, 16 кГц, до 2 минут.",
                "Expected up to two minutes of 16-bit, 16 kHz mono PCM."));
        }
        if (!pcm.length) return;
        const chunkSamples = 16000 * 5;
        withBuffer(Math.min(chunkSamples * 4, pcm.length * 2), pointer => {
            for (let offset = 0; offset < pcm.length; offset += chunkSamples * 2) {
                const count = Math.min(chunkSamples, (pcm.length - offset) / 2);
                const samples = new Float32Array(wasm.memory.buffer, pointer, count);
                for (let index = 0; index < count; index++) {
                    samples[index] = pcm.readInt16LE(offset + index * 2) / 32768;
                }
                push(pointer, count);
            }
        });
    }

    function openSession(language) {
        const session = withBytes(language, lang =>
            checked((error, size) => wasm.tinyasr_session_new(model, lang, wasm.tinyasr_clock(), 0, 0, error, size))
        );
        let committed = [];
        let partial = [];

        function consume(pointer) {
            if (!pointer) return;
            for (const event of JSON.parse(readString(pointer))) {
                if (event.type === "commit") {
                    committed.push(...event.words);
                    partial = [];
                } else if (event.type === "replace") {
                    committed = event.words;
                    partial = [];
                } else if (event.type === "partial") {
                    partial = [...event.open, ...event.tail];
                }
            }
        }

        return {
            push(pcm) {
                withPcm(pcm, (pointer, count) => consume(wasm.tinyasr_session_push(session, pointer, count)));
                return formatWords([...committed, ...partial]);
            },
            recentWords() {
                return [...committed, ...partial].slice(-24);
            },
            finish(pcm) {
                this.push(pcm);
                consume(wasm.tinyasr_session_finish(session));
                return formatWords(committed);
            },
            close: () => wasm.tinyasr_session_free(session),
        };
    }

    function openFile(language) {
        const file = withBytes(language, lang =>
            checked((error, size) => wasm.tinyasr_file_new(model, lang, 0, error, size))
        );
        const words = [];

        function drain() {
            let result;
            while ((result = wasm.tinyasr_file_next(file))) {
                for (const word of JSON.parse(readString(result))) words.push(word);
            }
        }

        return {
            push(pcm) {
                withPcm(pcm, (pointer, count) => {
                    wasm.tinyasr_file_push(file, pointer, count);
                    drain();
                });
            },
            finish() {
                wasm.tinyasr_file_finish(file);
                drain();
                return formatWords(words);
            },
            close: () => wasm.tinyasr_file_free(file),
        };
    }

    return { openFile, openSession, close: () => wasm.tinyasr_free(model) };
}

function send(message) {
    process.stdout.write(JSON.stringify(message) + "\n");
}

async function main() {
    let modelPath = process.argv[4] || path.join(assets, "en-ru-uk.tzf.gz");
    let engine = openModel(modelPath);
    let active;
    let file;
    try {
        send({ type: "ready" });
        const requests = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
        for await (const line of requests) {
            let id;
            try {
                const request = JSON.parse(line);
                id = request.id;
                const { action = "file", pcm = "" } = request;
                const language = Buffer.from((request.language || "ru") + "\0");
                if (typeof pcm !== "string") throw new Error(message("Ожидаются данные PCM.", "Expected PCM audio."));
                if (action === "select") {
                    if (active || file) throw new Error(message("Сеанс распознавания ещё активен.",
                        "A recognition session is still active."));
                    if (request.model !== modelPath) {
                        const candidate = openModel(request.model);
                        try {
                            candidate.openSession(language).close();
                        } catch (error) {
                            candidate.close();
                            throw error;
                        }
                        engine.close();
                        engine = candidate;
                        modelPath = request.model;
                    } else {
                        engine.openSession(language).close();
                    }
                    send({ id, type: "selected" });
                } else if (action === "start") {
                    active?.close();
                    active = undefined;
                    active = engine.openSession(language);
                    send({ id, type: "started" });
                } else if (action === "cancel") {
                    active?.close();
                    active = undefined;
                    send({ id, type: "cancelled" });
                } else if (action === "listen" && active) {
                    active.push(Buffer.from(pcm, "base64"));
                    send({ id, type: "heard", words: active.recentWords() });
                } else if (action === "push" && active) {
                    send({ id, type: "preview", text: active.push(Buffer.from(pcm, "base64")) });
                } else if (action === "finish" && active) {
                    const text = active.finish(Buffer.from(pcm, "base64"));
                    active.close();
                    active = undefined;
                    send({ id, type: "result", text });
                } else if (action === "file_start") {
                    file?.close();
                    file = undefined;
                    file = engine.openFile(language);
                    send({ id, type: "started" });
                } else if (action === "file_push" && file) {
                    file.push(Buffer.from(pcm, "base64"));
                    send({ id, type: "accepted" });
                } else if (action === "file_finish" && file) {
                    const text = file.finish();
                    file.close();
                    file = undefined;
                    send({ id, type: "result", text });
                } else if (action === "file") {
                    const oneShot = engine.openFile(language);
                    try {
                        oneShot.push(Buffer.from(pcm, "base64"));
                        send({ id, type: "result", text: oneShot.finish() });
                    } finally {
                        oneShot.close();
                    }
                } else {
                    throw new Error(message("Сеанс распознавания недоступен.", "No active recognition session."));
                }
            } catch (error) {
                active?.close();
                active = undefined;
                file?.close();
                file = undefined;
                send({ id, type: "error", text: error.message });
            }
        }
    } finally {
        active?.close();
        file?.close();
        engine.close();
    }
}

main().catch(error => {
    send({ type: "fatal", text: error.message });
    process.exitCode = 1;
});
