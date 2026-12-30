using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

internal static class Launcher
{
    private const string Title = "QuillPulse";
    private const string Ready = "ready";
    private static readonly bool Russian = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "ru";

    private static string Text(string ru, string en)
    {
        return Russian ? ru : en;
    }

    private static string DependencyLabel(string name)
    {
        if (name == "Модель речи") return Text(name, "speech model");
        if (name == "Лицензия TinyASR") return Text(name, "TinyASR license");
        return name;
    }
    [DllImport("kernel32.dll")]
    private static extern IntPtr GetCurrentProcess();
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool IsWow64Process2(IntPtr process, out ushort machine, out ushort nativeMachine);

    public sealed class Dependency
    {
        public string name { get; set; }
        public string url { get; set; }
        public string sha256 { get; set; }
        public string target { get; set; }
        public string kind { get; set; }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        bool prepareOnly = args.Contains("--prepare-only");
        string preparationLog = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "preparation.log");
        try
        {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            string manifestPath = Path.Combine(root, "dependencies.json");
            string arch = Architecture();
            byte[] manifest = File.ReadAllBytes(manifestPath);
            string revision;
            using (var stream = new MemoryStream(manifest))
                revision = Hash(stream).Substring(0, 12);
            string runtime = Path.Combine(root, "runtime");
            string payload = Path.Combine(runtime, arch + "-" + revision);
            if (!File.Exists(Path.Combine(payload, Ready)))
            {
                var entries = new JavaScriptSerializer().Deserialize<Dictionary<string, Dependency[]>>(
                    Encoding.UTF8.GetString(manifest));
                var dependencies = entries[arch].Concat(entries["common"]).ToArray();
                if (prepareOnly)
                    Download(runtime, payload, dependencies,
                             message => File.AppendAllText(preparationLog, message + Environment.NewLine));
                else if (!Setup(runtime, payload, dependencies))
                    return 1;
            }
            if (prepareOnly)
                return 0;

            var request = new ProcessStartInfo(Path.Combine(payload, "python", "pythonw.exe"));
            request.UseShellExecute = false;
            request.CreateNoWindow = true;
            request.WorkingDirectory = root;
            request.Arguments = "-B \"" + Path.Combine(root, "voice_input.py") + "\"" +
                                (args.Contains("--tray") ? " --tray" : "");
            request.EnvironmentVariables["VOICEINPUT_PAYLOAD"] = payload;
            request.EnvironmentVariables["VOICEINPUT_LAUNCHER"] = Application.ExecutablePath;
            using (Process.Start(request)) { }
            return 0;
        }
        catch (Exception error)
        {
            if (prepareOnly)
                File.AppendAllText(preparationLog, error.ToString() + Environment.NewLine);
            else
                MessageBox.Show(error.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    private static string Architecture()
    {
        try
        {
            ushort process, native;
            if (IsWow64Process2(GetCurrentProcess(), out process, out native))
            {
                if (native == 0xAA64)
                    return "arm64";
                if (native == 0x8664)
                    return "x64";
                throw new PlatformNotSupportedException(Text("Требуется Windows x64 или ARM64.", "Windows x64 or ARM64 is required."));
            }
        }
        catch (EntryPointNotFoundException) { }
        if (Environment.Is64BitOperatingSystem)
            return "x64";
        throw new PlatformNotSupportedException(Text("Требуется 64-разрядная Windows.", "64-bit Windows is required."));
    }

    private static bool Setup(string runtime, string payload, Dependency[] dependencies)
    {
        using (var window = new Form())
        {
            var label = new Label
            {
                Left = 18, Top = 18, Width = 395, Height = 52,
                Text = Text("Первый запуск. Загружаю модель и компоненты для работы офлайн.",
                            "First launch. Downloading the model and components for offline use.")
            };
            var indicator = new ProgressBar
            {
                Left = 18, Top = 82, Width = 395, Height = 20, Style = ProgressBarStyle.Marquee
            };
            window.Text = Title;
            window.ClientSize = new Size(432, 122);
            window.FormBorderStyle = FormBorderStyle.FixedDialog;
            window.MinimizeBox = false;
            window.MaximizeBox = false;
            window.StartPosition = FormStartPosition.CenterScreen;
            window.Controls.Add(label);
            window.Controls.Add(indicator);
            window.Shown += async delegate
            {
                IProgress<string> status = new Progress<string>(message => label.Text = message);
                try
                {
                    await Task.Run(() => Download(runtime, payload, dependencies, status.Report));
                    window.DialogResult = DialogResult.OK;
                }
                catch (Exception error)
                {
                    MessageBox.Show(window, Text("Не удалось подготовить QuillPulse.", "Could not set up QuillPulse.") + "\n\n" + error.Message,
                        Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
                    window.DialogResult = DialogResult.Cancel;
                }
            };
            return window.ShowDialog() == DialogResult.OK;
        }
    }

    private static void Download(string runtime, string payload, Dependency[] dependencies, Action<string> status)
    {
        Directory.CreateDirectory(runtime);
        string lockPath = Path.Combine(runtime, "setup.lock");
        using (var mutex = new FileStream(lockPath, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None))
        {
            if (File.Exists(Path.Combine(payload, Ready)))
                return;
            string staging = Path.Combine(runtime, ".setup-" + Guid.NewGuid().ToString("N").Substring(0, 8));
            Directory.CreateDirectory(staging);
            try
            {
                ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
                using (var client = new WebClient())
                {
                    string download = Path.Combine(staging, "package.download");
                    for (int i = 0; i < dependencies.Length; i++)
                    {
                        var dependency = dependencies[i];
                        status(String.Format(Text("Загрузка {0} из {1}. {2}", "Downloading {0} of {1}. {2}"),
                                             i+1, dependencies.Length, DependencyLabel(dependency.name)));
                        client.DownloadFile(new Uri(dependency.url), download);
                        using (var file = File.OpenRead(download))
                        {
                            if (!String.Equals(Hash(file), dependency.sha256, StringComparison.OrdinalIgnoreCase))
                                throw new IOException(Text("Контрольная сумма не совпала. ", "Checksum mismatch. ") +
                                                      DependencyLabel(dependency.name));
                        }
                        string target = SafePath(staging, dependency.target);
                        if (dependency.kind == "file")
                        {
                            Directory.CreateDirectory(Path.GetDirectoryName(target));
                            File.Move(download, target);
                        }
                        else
                        {
                            Extract(download, target, dependency.kind == "node", dependency.name == "PySide6");
                            File.Delete(download);
                        }
                    }
                }
                string python = Path.Combine(staging, "python");
                File.WriteAllText(Path.Combine(python, "python313._pth"),
                    "python313.zip\r\n.\r\npackages\r\n..\\..\\..\r\nimport site\r\n", Encoding.ASCII);
                status(Text("Проверяю установленные компоненты…", "Checking the installed components…"));
                CheckPython(python);
                File.WriteAllText(Path.Combine(staging, Ready), "");
                Directory.Move(staging, payload);
            }
            finally
            {
                if (Directory.Exists(staging))
                    Directory.Delete(staging, true);
            }
        }
    }

    private static string SafePath(string root, string relative)
    {
        string prefix = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        string path = Path.GetFullPath(Path.Combine(root, relative));
        if (!path.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
            throw new IOException(Text("Пакет содержит недопустимый путь.", "The package contains an invalid path."));
        return path;
    }

    private static void Extract(string package, string target, bool node, bool qt)
    {
        Directory.CreateDirectory(target);
        using (var archive = ZipFile.OpenRead(package))
        {
            foreach (var entry in archive.Entries)
            {
                if (String.IsNullOrEmpty(entry.Name))
                    continue;
                if (node && (entry.FullName.Count(ch => ch == '/') != 1 ||
                             (entry.Name != "node.exe" && entry.Name != "LICENSE")))
                    continue;
                // VoiceInput uses Qt Widgets. QML and headers are unused at runtime.
                if (qt && (entry.FullName.StartsWith("PySide6/qml/", StringComparison.Ordinal) ||
                           entry.FullName.StartsWith("PySide6/include/", StringComparison.Ordinal) ||
                           entry.FullName.StartsWith("PySide6/typesystems/", StringComparison.Ordinal)))
                    continue;
                string path = SafePath(target, node ? entry.Name : entry.FullName);
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                entry.ExtractToFile(path, false);
            }
        }
    }

    private static string Hash(Stream stream)
    {
        using (var algorithm = SHA256.Create())
            return BitConverter.ToString(algorithm.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }

    private static void CheckPython(string python)
    {
        var request = new ProcessStartInfo(Path.Combine(python, "python.exe"),
            "-B -c \"from PySide6 import QtWidgets; import av, audio_files, voice_input\"");
        request.UseShellExecute = false;
        request.CreateNoWindow = true;
        request.RedirectStandardError = true;
        using (var process = Process.Start(request))
        {
            string errors = process.StandardError.ReadToEnd();
            process.WaitForExit();
            if (process.ExitCode != 0)
                throw new IOException(Text("Не загрузились компоненты интерфейса или аудиодекодер.\n",
                                           "Could not load the interface components or audio decoder.\n") + errors);
        }
    }
}
