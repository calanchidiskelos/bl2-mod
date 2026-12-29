// Windowed .NET Framework launcher. No installation of desktop Python or changes to PATH.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;

#if SERVER_UPDATER
[assembly: AssemblyTitle("BL2 Mod Server Updater")]
[assembly: AssemblyDescription("Aggiornamento manuale del monitor BL2 Mod Server")]
#elif UPDATER
[assembly: AssemblyTitle("BL2 Mod Updater")]
[assembly: AssemblyDescription("Aggiornamento manuale di BL2 Mod")]
#else
[assembly: AssemblyTitle("BL2 Mod")]
[assembly: AssemblyDescription("Installazione e manutenzione di BL2 Mod")]
#endif
[assembly: AssemblyProduct("BL2 Mod")]
[assembly: AssemblyVersion(Build.Version)]
[assembly: AssemblyFileVersion(Build.Version)]
[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.8")]

internal static class Setup
{
#if SERVER_UPDATER
    const string Title = "Aggiornamento BL2 Mod Server " + Build.Version;
    const string ErrorHint = "Verifica lo spazio temporaneo e il file Updater-Server.exe.";
#elif UPDATER
    const string Title = "Aggiornamento BL2 Mod " + Build.Version;
    const string ErrorHint = "Controlla lo spazio temporaneo e l’integrità di Updater.exe.";
#else
    const string Title = "Installazione BL2 Mod " + Build.Version;
    const string ErrorHint = "Controlla lo spazio temporaneo e l’integrità dell’installatore.";
#endif
    static readonly List<string> files = new List<string>();
    static readonly List<string> directories = new List<string>();

    static string DirectoryFor(string path)
    {
        if (!Directory.Exists(path)) {
            Directory.CreateDirectory(path);
            directories.Add(path);
        }
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new InvalidDataException();
        return path;
    }

    static void Unpack(string root)
    {
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("Payload"))
        using (var hash = SHA256.Create()) {
            if (stream == null || BitConverter.ToString(hash.ComputeHash(stream)).Replace("-", "") != Build.Digest)
                throw new InvalidDataException("Archivio danneggiato.");
            stream.Position = 0;
            using (var zip = new ZipArchive(stream, ZipArchiveMode.Read)) {
                long total = 0;
                foreach (var item in zip.Entries) {
                    var parts = item.FullName.Split('/');
                    if (parts.Length < 2 || (parts[0] != "app" && parts[0] != "python")
                        || item.Length <= 0 || (total += item.Length) > 96 * 1024 * 1024)
                        throw new InvalidDataException();
                    var parent = root;
                    for (int i = 0; i < parts.Length; ++i) {
                        var leaf = parts[i];
                        if (String.IsNullOrWhiteSpace(leaf) || leaf.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0
                            || leaf.EndsWith(".") || leaf != leaf.Trim())
                            throw new InvalidDataException();
                        string path = Path.Combine(parent, leaf);
                        if (i < parts.Length - 1) {
                            parent = DirectoryFor(path);
                        } else {
                            using (var src = item.Open())
                            using (var dst = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                                files.Add(path);
                                src.CopyTo(dst);
                                if (dst.Length != item.Length) throw new InvalidDataException();
                            }
                        }
                    }
                }
            }
        }
    }

    static int Run(string root, bool check, bool autoHost)
    {
        string options = check ? " --check" : autoHost ? " --auto-host" : "";
#if !UPDATER
        if (!Redist.Ready()) options = " --vc-needed" + options;
#endif
        var exe = Path.Combine(root, "python", "python.exe");
        var start = new ProcessStartInfo(exe, "-I -S -B -X utf8 app" + options) {
            WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        start.EnvironmentVariables["PATH"] = Environment.SystemDirectory;
#if UPDATER
        // The child's working directory is temporary. Bind it to this launcher.
        start.EnvironmentVariables["BL2_UPDATER_EXE"] = Assembly.GetExecutingAssembly().Location;
#elif SERVER_MONITOR
        start.EnvironmentVariables["BL2_MONITOR_EXE"] = Assembly.GetExecutingAssembly().Location;
#endif
        foreach (var key in new[] {"TCL_LIBRARY","TCLLIBPATH","TK_LIBRARY","PYTHONPATH","PYTHONHOME"})
            start.EnvironmentVariables.Remove(key);
        using (var p = Process.Start(start)) {
            var output = p.StandardOutput.ReadToEndAsync();
            var errors = p.StandardError.ReadToEndAsync();
            p.WaitForExit();
            if (check) {
                var stdout = Encoding.UTF8.GetBytes(output.Result);
                var stderr = Encoding.UTF8.GetBytes(errors.Result);
                Console.OpenStandardOutput().Write(stdout, 0, stdout.Length);
                Console.OpenStandardError().Write(stderr, 0, stderr.Length);
            }
            return p.ExitCode;
        }
    }

    static void Clean()
    {
        // Only delete the files we created, then the empty directories in reverse order.
        foreach (var file in files) {
            try { File.Delete(file); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
        directories.Reverse();
        foreach (var path in directories) {
            try { Directory.Delete(path, false); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }

    [STAThread]
    static int Main(string[] args)
    {
        bool check = args.Length == 1 && args[0] == "--check";
        bool autoHost = false;
#if SERVER_MONITOR
        if (args.Length == 1 && (args[0] == "--on-logon" || args[0] == "--check-steam")) {
            try { return SteamBoot.Boot(args[0] == "--check-steam"); }
            catch (Exception) { return 1; }
        }
        autoHost = args.Length == 1 && args[0] == "--auto-host";
#endif
        if (!check && !autoHost && args.Length != 0) return 2;
        try {
            string root = Path.Combine(Path.GetTempPath(), "BL2-Setup-" + Guid.NewGuid().ToString("N"));
            if (Directory.Exists(root) || root.StartsWith(@"\\"))
                throw new IOException("Cartella temporanea non disponibile.");
            Unpack(DirectoryFor(root));
            int result = Run(root, check, autoHost);
            if (check) return result;
#if !UPDATER
            if (result == 73) {
                if (!Redist.Offer()) return 1;
                result = Run(root, false, false);
            }
#endif
            if (result != 0) throw new InvalidOperationException("Impossibile avviare il pannello.");
            return 0;
        }
        catch (Exception ex) {
            if (check) Console.Error.WriteLine(ex.Message);
            else MessageBox.Show(ErrorHint + "\n\n" + ex.Message, Title,
                                 MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        finally { Clean(); }
    }
}
