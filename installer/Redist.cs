// The game and the three native Willow2 libraries are x86, even on x64 Windows.
// Microsoft Learn: cpp/windows/latest-supported-vc-redist
using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Windows.Forms;
using Microsoft.Win32;

internal static class Redist
{
    const string Title = "BL2 Mod    •    Microsoft Visual C++ x86";
    const string Name = "VC_redist.x86.exe";
    const string Url = "https://aka.ms/vc14/vc_redist.x86.exe";
    const string SteamHash = "067B997E8E2D444EDA6F5ADCE816FCAB23154192C4C04F8EEBB24B01A757F4BF";
    const string Publisher = "CN=Microsoft Corporation, O=Microsoft Corporation, L=Redmond, S=Washington, C=US";

    // ddraw.dll, unrealsdk.dll and pyunrealsdk.dll were linked with MSVC 14.51.
    static bool Supported(FileVersionInfo info)
    {
        return info.FileMajorPart == 14 && info.FileMinorPart >= 51;
    }

    internal static bool Ready()
    {
        try {
            string dir = Environment.GetFolderPath(Environment.Is64BitOperatingSystem
                ? Environment.SpecialFolder.SystemX86 : Environment.SpecialFolder.System);
            return dir.Length > 0 && File.Exists(Path.Combine(dir, "ucrtbase.dll"))
                && Supported(FileVersionInfo.GetVersionInfo(Path.Combine(dir, "msvcp140.dll")))
                && Supported(FileVersionInfo.GetVersionInfo(Path.Combine(dir, "vcruntime140.dll")));
        }
        catch (IOException) { return false; }
        catch (UnauthorizedAccessException) { return false; }
    }

    static bool KnownSteamCopy(Stream stream)
    {
        if (stream.Length != 6917368) return false;
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "") == SteamHash;
    }

    static string SteamPackage()
    {
        foreach (var hive in new[] {RegistryHive.CurrentUser, RegistryHive.LocalMachine}) {
            try {
                using (var root = RegistryKey.OpenBaseKey(hive, RegistryView.Registry32))
                using (var key = root.OpenSubKey(@"Software\Valve\Steam")) {
                    if (key == null) continue;
                    string dir = key.GetValue(hive == RegistryHive.CurrentUser ? "SteamPath" : "InstallPath") as string;
                    if (String.IsNullOrEmpty(dir) || dir.Length < 3 || dir[1] != ':' ||
                        (dir[2] != '/' && dir[2] != '\\')) continue;
                    string path = Path.Combine(Path.GetFullPath(dir),
                        @"steamapps\common\Steamworks Shared\_CommonRedist\vcredist\2022", Name);
                    if (new DriveInfo(Path.GetPathRoot(path)).DriveType != DriveType.Fixed) continue;
                    using (var file = File.OpenRead(path))
                        if (KnownSteamCopy(file)) return path;
                }
            }
            catch (IOException) { }
            catch (ArgumentException) { }
            catch (UnauthorizedAccessException) { }
            catch (System.Security.SecurityException) { }
        }
        return null;
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct TrustFile {
        public uint Size;
        public string Path;
        public IntPtr Handle, Subject;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct TrustData {
        public uint Size;
        public IntPtr Callback, Client;
        public uint UI, Revocation, Kind;
        public IntPtr File;
        public uint Action;
        public IntPtr State, URL;
        public uint Flags, Context;
        public IntPtr SignatureSettings;
    }

    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("wintrust.dll", ExactSpelling = true)]
    static extern int WinVerifyTrust(IntPtr window, ref Guid policy, ref TrustData data);
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("wintrust.dll", ExactSpelling = true)]
    static extern IntPtr WTHelperProvDataFromStateData(IntPtr state);
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("wintrust.dll", ExactSpelling = true)]
    static extern IntPtr WTHelperGetProvSignerFromChain(IntPtr data, uint index, bool counter, uint counterIndex);
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("wintrust.dll", ExactSpelling = true)]
    static extern IntPtr WTHelperGetProvCertFromChain(IntPtr signer, uint index);

    // Check the publisher of the actual Authenticode signature Windows verified.
    static bool MicrosoftSigned(FileStream file, bool downloaded)
    {
        var policy = new Guid("00AAC56B-CD44-11D0-8CC2-00C04FC295EE");
        var subject = new TrustFile {
            Size = (uint)Marshal.SizeOf(typeof(TrustFile)), Path = file.Name,
            Handle = file.SafeFileHandle.DangerousGetHandle()
        };
        var trust = new TrustData {
            Size = (uint)Marshal.SizeOf(typeof(TrustData)), UI = 2, Kind = 1, Action = 1,
            // Disable weak hashes. Steam's pinned copy is checked offline.
            // For a download enforce web policy and verify revocation.
            Flags = 0x2000u | (downloaded ? 0x4080u : 0x1000u),
            File = Marshal.AllocHGlobal((int)subject.Size)
        };
        Marshal.StructureToPtr(subject, trust.File, false);
        try {
            if (WinVerifyTrust(new IntPtr(-1), ref policy, ref trust) != 0 || trust.State == IntPtr.Zero)
                return false;
            IntPtr provider = WTHelperProvDataFromStateData(trust.State);
            if (provider == IntPtr.Zero) return false;
            IntPtr signer = WTHelperGetProvSignerFromChain(provider, 0, false, 0);
            if (signer == IntPtr.Zero) return false;
            IntPtr leaf = WTHelperGetProvCertFromChain(signer, 0);
            if (leaf == IntPtr.Zero) return false;
            // CRYPT_PROVIDER_CERT starts with cbStruct and aligned PCCERT_CONTEXT.
            IntPtr cert = Marshal.ReadIntPtr(leaf, IntPtr.Size);
            if (cert == IntPtr.Zero) return false;
            using (var publisher = new X509Certificate2(cert))
                return publisher.Subject == Publisher;
        }
        finally {
            trust.Action = 2; // WTD_STATEACTION_CLOSE
            WinVerifyTrust(new IntPtr(-1), ref policy, ref trust);
            Marshal.DestroyStructure(trust.File, typeof(TrustFile));
            Marshal.FreeHGlobal(trust.File);
            GC.KeepAlive(file);
        }
    }

    static void Download(Stream output)
    {
        Uri url = new Uri(Url);
        for (int i = 0; i < 5; i++) {
            if (url.Scheme != "https" || !url.IsDefaultPort || url.UserInfo.Length != 0 ||
                (url.Host != "aka.ms" && url.Host != "download.visualstudio.microsoft.com" &&
                 url.Host != "download.microsoft.com" && url.Host != "go.microsoft.com"))
                throw new InvalidDataException();
            var request = (HttpWebRequest)WebRequest.Create(url);
            request.AllowAutoRedirect = false;
            request.Timeout = request.ReadWriteTimeout = 30000;
            using (var response = (HttpWebResponse)request.GetResponse()) {
                if ((int)response.StatusCode >= 300 && (int)response.StatusCode <= 399) {
                    url = new Uri(url, response.Headers["Location"]);
                    continue;
                }
                if (response.StatusCode != HttpStatusCode.OK) throw new InvalidDataException();
                using (var input = response.GetResponseStream()) {
                    var buffer = new byte[65536];
                    int count;
                    while ((count = input.Read(buffer, 0, buffer.Length)) > 0) {
                        if (output.Length + count > 32 * 1024 * 1024) throw new InvalidDataException();
                        output.Write(buffer, 0, count);
                    }
                }
                return;
            }
        }
        throw new InvalidDataException();
    }

    static bool Run(string path, bool downloaded)
    {
        // Keep the file locked against replacement through verification and launch.
        using (var file = File.OpenRead(path)) {
            if (!downloaded && !KnownSteamCopy(file)) throw new InvalidDataException();
            file.Position = 0;
            if (!MicrosoftSigned(file, downloaded)) throw new InvalidDataException();
            var info = FileVersionInfo.GetVersionInfo(path);
            if (!Supported(info) || !Name.Equals(info.OriginalFilename, StringComparison.OrdinalIgnoreCase)
                || info.CompanyName != "Microsoft Corporation") throw new InvalidDataException();
            var start = new ProcessStartInfo(path, "/install /norestart") {
                UseShellExecute = true, WorkingDirectory = Path.GetDirectoryName(path)
            };
            using (var proc = Process.Start(start)) {
                if (proc == null) return false;
                proc.WaitForExit();
                if (proc.ExitCode == 3010) {
                    MessageBox.Show("Microsoft richiede un riavvio di Windows. Riavvia quando vuoi e riapri BL2 Mod.", Title);
                    return false;
                }
                return Ready();
            }
        }
    }

    internal static bool Offer()
    {
        if (Ready()) return true;
        string local = SteamPackage();
        string prompt = "Il gioco richiede Microsoft Visual C++ x86 14.51 o successivo.\n\n"
            + (local != null ? "Vuoi avviare il programma Microsoft già presente nella libreria Steam?"
                             : "Vuoi scaricare il programma ufficiale da Microsoft e avviarlo?\n" + Url)
            + "\n\nDovrai confermare l’installazione nella finestra di Microsoft. Il PC non sarà riavviato automaticamente.";
        if (MessageBox.Show(prompt, Title, MessageBoxButtons.YesNo, MessageBoxIcon.Question,
                            MessageBoxDefaultButton.Button2) != DialogResult.Yes) return false;
        string folder = Path.Combine(Path.GetTempPath(), "BL2-Mod-" + Guid.NewGuid().ToString("N"));
        string path = Path.Combine(folder, Name);
        bool created = false;
        try {
            Directory.CreateDirectory(folder);
            using (var output = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                created = true;
                if (local == null) {
                    // A standalone csc build can still default to TLS 1.0 on .NET 4.8.
                    var previous = ServicePointManager.SecurityProtocol;
                    try {
                        ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
                        Download(output);
                    }
                    finally { ServicePointManager.SecurityProtocol = previous; }
                }
                else using (var input = File.OpenRead(local)) {
                    if (input.Length != 6917368) throw new InvalidDataException();
                    input.CopyTo(output);
                }
            }
            return Run(path, local == null);
        }
        catch (Exception) {
            MessageBox.Show("Installazione del componente non confermata. Puoi usare il pacchetto x86 ufficiale e riaprire BL2 Mod.\n\n" + Url,
                            Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return false;
        }
        finally {
            try {
                if (created) File.Delete(path);
                Directory.Delete(folder, false);
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }
}
