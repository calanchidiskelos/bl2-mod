using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Threading;
using Microsoft.Win32;

// Steam normally starts from the existing per-user Run entry.
// Do not launch a second copy, automate Steam Guard, or read login data.
internal static class SteamBoot
{
    static string InstalledClient()
    {
        using (var hive = RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, RegistryView.Registry32))
        using (var key = hive.OpenSubKey(@"SOFTWARE\Valve\Steam"))
        {
            if (key == null || key.GetValueKind("InstallPath") != RegistryValueKind.String) return null;
            var path = (string)key.GetValue("InstallPath");
            if (String.IsNullOrEmpty(path) || path.StartsWith(@"\\") || !Path.IsPathRooted(path)) return null;
            var root = new DirectoryInfo(path);
            for (var d = root; d != null; d = d.Parent)
                if (!d.Exists || (d.Attributes & FileAttributes.ReparsePoint) != 0) return null;
            var file = new FileInfo(Path.Combine(root.FullName, "steam.exe"));
            if (!file.Exists || (file.Attributes & FileAttributes.ReparsePoint) != 0) return null;
            return file.FullName;
        }
    }

    // WinVerifyTrust without network lookups or dialogs. Validate the publisher
    // before the optional fallback launch rather than trusting a PATH lookup.
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
    struct TrustFile
    {
        public uint size;
        public string path;
        public IntPtr handle, subject;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct TrustData
    {
        public uint size;
        public IntPtr policy, client;
        public uint ui, revocation, choice;
        public IntPtr file;
        public uint stateAction;
        public IntPtr state, url;
        public uint flags, context;
        public IntPtr signatureSettings;
    }
    [DllImport("wintrust.dll", ExactSpelling=true)]
    static extern int WinVerifyTrust(IntPtr window, ref Guid policy, ref TrustData data);

    static bool SignedSteam(string path)
    {
        var guid = new Guid("00AAC56B-CD44-11d0-8CC2-00C04FC295EE");
        var info = new TrustFile {size=(uint)Marshal.SizeOf(typeof(TrustFile)), path=path};
        var ptr = Marshal.AllocHGlobal((int)info.size);
        try {
            Marshal.StructureToPtr(info,ptr,false);
            try {
                var trust = new TrustData {size=(uint)Marshal.SizeOf(typeof(TrustData)),
                    ui=2, choice=1, file=ptr, flags=0x1000};
                if (WinVerifyTrust(new IntPtr(-1),ref guid,ref trust) != 0) return false;
            } finally { Marshal.DestroyStructure(ptr,typeof(TrustFile)); }
        } finally { Marshal.FreeHGlobal(ptr); }
        using (var cert = new X509Certificate2(X509Certificate.CreateFromSignedFile(path))) {
            var publisher = cert.GetNameInfo(X509NameType.SimpleName,false);
            return publisher == "Valve Corp." || publisher == "Valve Corporation";
        }
    }

    static bool LoginConfirmed(string path, DateTime started)
    {
        bool online = false;
        // Read only the tail. Session timestamps in Steam's connection log
        // are local and rounded down to the second. A newer logout wins.
        using (var file = new FileStream(path,FileMode.Open,FileAccess.Read,
                                         FileShare.ReadWrite | FileShare.Delete))
        {
            long start = Math.Max(0L,file.Length - 1024 * 1024);
            file.Position = start;
            using (var reader = new StreamReader(file, Encoding.UTF8)) {
                if (start != 0) reader.ReadLine();
                string line;
                var earliest = started.AddTicks(-(started.Ticks % TimeSpan.TicksPerSecond));
                while ((line = reader.ReadLine()) != null) {
                    DateTime stamp;
                    if (line.Length < 23 || line[0] != '[' || line[20] != ']' ||
                        !DateTime.TryParseExact(line.Substring(1,19), "yyyy-MM-dd HH:mm:ss",
                            CultureInfo.InvariantCulture, DateTimeStyles.None, out stamp) ||
                        stamp < earliest || stamp > DateTime.Now.AddSeconds(5)) continue;
                    if (line.Contains("RecvMsgClientLogOnResponse()")) {
                        if (line.Contains("'OK'")) online = true;
                        else if (!line.Contains("processing complete")) online = false;
                    } else if (line.Contains("Disconnected") || line.Contains("Logged Off,") ||
                               line.Contains("Logging Off,") || line.Contains("LogOff()") ||
                               line.Contains("[Connecting,") || line.Contains("[Logging On,")) {
                        online = false;
                    } else if (line.Contains("[Logged On,")) {
                        // The earlier response may have rolled out of the log.
                        online = true;
                    }
                }
            }
        }
        return online;
    }

    static bool Online(Process client, string exe, int session)
    {
        if (client.SessionId != session ||
            !String.Equals(client.MainModule.FileName,exe,StringComparison.OrdinalIgnoreCase)) return false;
        using (var key = Registry.CurrentUser.OpenSubKey(@"Software\Valve\Steam\ActiveProcess")) {
            if (key == null || !Object.Equals(key.GetValue("pid"), client.Id) ||
                Object.Equals(key.GetValue("ActiveUser",0), 0) || !(key.GetValue("ActiveUser") is int)) return false;
        }
        var log = Path.Combine(Path.GetDirectoryName(exe), "logs", "connection_log.txt");
        return LoginConfirmed(log, client.StartTime) && !client.HasExited;
    }

    internal static bool WaitOnline(Action<string> log, bool probeOnly)
    {
        var clock = Stopwatch.StartNew();
        bool attempted = false;
        int session;
        using (var self = Process.GetCurrentProcess()) session = self.SessionId;
        if (!probeOnly) log("Attendo Steam e la conferma della connessione.");
        do {
            try {
                var exe = InstalledClient();
                var list = Process.GetProcessesByName("steam");
                try {
                    if (exe != null && list.Length == 1 && Online(list[0],exe,session)) {
                        log("Connessione Steam confermata.");
                        return true;
                    }
                    if (exe != null && list.Length == 0 && !probeOnly && !attempted &&
                        clock.Elapsed >= TimeSpan.FromSeconds(45)) {
                        // Prevent replacements between the signature check and launch.
                        using (File.Open(exe,FileMode.Open,FileAccess.Read,FileShare.Read)) {
                            if (!SignedSteam(exe)) {
                                log("Firma del client Steam non confermata. Avvio sospeso.");
                                return false;
                            }
                            var race = Process.GetProcessesByName("steam");
                            foreach (var process in race) process.Dispose();
                            if (race.Length == 0) {
                                attempted = true;
                                using (Process.Start(new ProcessStartInfo(exe,"-silent") {
                                    WorkingDirectory=Path.GetDirectoryName(exe),
                                    UseShellExecute=false, CreateNoWindow=true
                                })) {}
                                log("Apertura di Steam richiesta.");
                            }
                        }
                    }
                } finally {foreach (var process in list) process.Dispose();}
            } catch (Exception) {
                // Startup, a self-update or a rotating log can briefly hide the client.
            }
            if (probeOnly) return false;
            Thread.Sleep(3000);
        } while (clock.Elapsed < TimeSpan.FromMinutes(10));
        log("Steam non conferma la connessione. Controlla accesso e Steam Guard.");
        return false;
    }

    const string StartupKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    const string StartupName = "BL2 Mod Server";

    static bool Enabled(string folder) {
        using(var key=Registry.CurrentUser.OpenSubKey(StartupKey)) {
            var command=key==null ? null : key.GetValue(StartupName,null,RegistryValueOptions.DoNotExpandEnvironmentNames) as string;
            const string suffix="\" --on-logon";
            if(String.IsNullOrEmpty(command) || !command.StartsWith("\"") || !command.EndsWith(suffix,StringComparison.Ordinal)) return false;
            string path=command.Substring(1,command.Length-1-suffix.Length);
            return String.Equals(folder,Path.GetDirectoryName(path),StringComparison.OrdinalIgnoreCase)
                && System.Text.RegularExpressions.Regex.IsMatch(Path.GetFileName(path),@"\ABL2-Mod-Server-[0-9]+\.[0-9]+\.[0-9]+\.exe\z",System.Text.RegularExpressions.RegexOptions.IgnoreCase);
        }
    }

    static void Note(string message) {
        try {
            var root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"BL2 Mod","Server");
            var file=Path.Combine(root,"avvio.log");
            if(!Directory.Exists(root) || (File.GetAttributes(root)&FileAttributes.ReparsePoint)!=0) return;
            var info=new FileInfo(file);
            if(info.Exists && ((info.Attributes&FileAttributes.ReparsePoint)!=0 || info.Length>131072)) return;
            File.AppendAllText(file, DateTime.Now.ToString("s")+"  "+message+Environment.NewLine,Encoding.UTF8);
        } catch(Exception) {}
    }

    static bool Busy() {
        foreach (var p in Process.GetProcesses()) {
            using(p) {
                try {
                    if(p.ProcessName.Equals("Borderlands2",StringComparison.OrdinalIgnoreCase)
                            || (p.Id!=SelfId && p.ProcessName.StartsWith("BL2-Mod-Server-",StringComparison.OrdinalIgnoreCase)))
                        return true;
                } catch (InvalidOperationException) {}
            }
        }
        return false;
    }
    static readonly int SelfId = Process.GetCurrentProcess().Id;

    static string Latest(string folder) {
        Version best=null;
        string candidate=null;
        foreach (var file in new DirectoryInfo(folder).EnumerateFiles("BL2-Mod-Server-*.exe")) {
            Version version;
            var match=System.Text.RegularExpressions.Regex.Match(file.Name,@"\ABL2-Mod-Server-([0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6})\.exe\z");
            if (!match.Success || (file.Attributes&FileAttributes.ReparsePoint)!=0 ||
                !Version.TryParse(match.Groups[1].Value,out version) || version<new Version(0,10,7)) continue;
            var info=FileVersionInfo.GetVersionInfo(file.FullName);
            if (info.ProductName!="BL2 Mod" || info.FileDescription!="BL2 Mod" || info.FileVersion!=version.ToString()) continue;
            if(best==null || version>best){best=version;candidate=file.FullName;}
        }
        return candidate;
    }

    internal static int Boot(bool probe) {
        var self=System.Reflection.Assembly.GetExecutingAssembly().Location;
        var folder=Path.GetDirectoryName(self);
        if(probe) {
            bool connected=WaitOnline(delegate(string ignored){},true);
            var text=String.Format("Steam={0} Startup={1} Latest={2} Busy={3}\n",connected,Enabled(folder),Path.GetFileName(Latest(folder)),Busy());
            var bytes=Encoding.UTF8.GetBytes(text);
            Console.OpenStandardOutput().Write(bytes,0,bytes.Length);
            return connected ? 0 : 1;
        }
        bool created;
        using(var guard=new Mutex(true,@"Local\BL2Mod.Logon.49520",out created)) {
            if(!created || !Enabled(folder) || Busy()) return 0;
            try {
                if(!WaitOnline(Note,false)) return 1;
                if(!Enabled(folder) || Busy())return 0;
                var target=Latest(folder);
                if(target==null){Note("Monitor non trovato.");return 1;}
                using(File.Open(target,FileMode.Open,FileAccess.Read,FileShare.Read)) {
                    Note("Avvio "+Path.GetFileName(target));
                    using(Process.Start(new ProcessStartInfo(target,"--auto-host") {
                        WorkingDirectory=folder,UseShellExecute=false
                    })) {}
                }
                return 0;
            } finally {guard.ReleaseMutex();}
        }
    }
}
