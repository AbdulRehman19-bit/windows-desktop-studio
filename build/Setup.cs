// Desktop Studio setup: installs for the current user only, no administrator rights.
// Run with no arguments to install, /uninstall to remove, /quiet to skip the questions.
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

static class Setup
{
    const string Name = "Desktop Studio";
    const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\DesktopStudio";

    static readonly string Target = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\DesktopStudio");

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern IntPtr FindWindow(string cls, string title);

    [DllImport("user32.dll")]
    static extern bool PostMessage(IntPtr window, uint message, IntPtr w, IntPtr l);

    [STAThread]
    static int Main(string[] args)
    {
        bool quiet = args.Contains("/quiet");
        bool remove = args.Contains("/uninstall");
        string question = remove
            ? "Remove Desktop Studio from this PC?"
            : "Install Desktop Studio?\n\nIt adds a desktop clock and a music popup, and starts with Windows. " +
              "Other features can be switched on inside the app.";
        if (!quiet && MessageBox.Show(question, Name, MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK)
            return 1;
        try
        {
            if (!Environment.Is64BitOperatingSystem || WindowsBuild() < 22000)
                throw new Exception("Desktop Studio needs Windows 11.");
            if (remove) Uninstall(); else Install();
            if (!quiet)
                MessageBox.Show(remove ? "Desktop Studio was removed."
                    : "Installed. Open Desktop Studio from the Start menu or the desktop to change things.", Name);
            return 0;
        }
        catch (Exception error)
        {
            if (!quiet) MessageBox.Show(error.Message, Name, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 2;
        }
    }

    // Environment.OSVersion reports Windows 8 to programs without a manifest, so ask the registry
    static int WindowsBuild()
    {
        return int.Parse((string)Registry.GetValue(
            @"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion", "CurrentBuildNumber", "0"));
    }

    static string Pythonw { get { return Path.Combine(Target, @"runtime\pythonw.exe"); } }

    static string Folder(Environment.SpecialFolder folder) { return Environment.GetFolderPath(folder); }

    static string[] Shortcuts()
    {
        return new[] { Environment.SpecialFolder.Programs, Environment.SpecialFolder.DesktopDirectory,
                       Environment.SpecialFolder.Startup }
            .Select(f => Path.Combine(Folder(f), Name + ".lnk")).ToArray();
    }

    // Ask the app to quit, so that it puts windows and the taskbar back itself, then end what is left.
    static void Stop()
    {
        IntPtr window = FindWindow("ClockWidgetControl", null);
        if (window != IntPtr.Zero)
        {
            PostMessage(window, 0x10, IntPtr.Zero, IntPtr.Zero);
            Thread.Sleep(2500);
        }
        foreach (Process process in Process.GetProcessesByName("pythonw").Concat(Process.GetProcessesByName("python")))
        {
            try
            {
                if (process.MainModule.FileName.StartsWith(Target + @"\", StringComparison.OrdinalIgnoreCase))
                {
                    process.Kill();
                    process.WaitForExit(3000);
                }
            }
            catch (Exception) { }  // another user's process, or already gone
        }
    }

    static void Install()
    {
        Stop();
        // replace the program files; settings next to them are kept
        string runtime = Path.Combine(Target, "runtime");
        if (Directory.Exists(runtime)) Directory.Delete(runtime, true);
        Directory.CreateDirectory(Target);
        using (Stream data = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip"))
        using (ZipArchive zip = new ZipArchive(data))
        {
            foreach (ZipArchiveEntry entry in zip.Entries)
            {
                string path = Path.Combine(Target, entry.FullName.Replace('/', '\\'));
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                entry.ExtractToFile(path, true);
            }
        }
        string copy = Path.Combine(Target, "Uninstall.exe");
        File.Copy(Assembly.GetExecutingAssembly().Location, copy, true);

        string script = Path.Combine(Target, @"app\clock.pyw");
        Type shellType = Type.GetTypeFromProgID("WScript.Shell");
        object shell = Activator.CreateInstance(shellType);
        foreach (string link in Shortcuts())
        {
            object shortcut = shellType.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { link });
            bool startup = link.StartsWith(Folder(Environment.SpecialFolder.Startup), StringComparison.OrdinalIgnoreCase);
            Set(shortcut, "TargetPath", Pythonw);
            Set(shortcut, "Arguments", "\"" + script + "\"" + (startup ? " --startup" : ""));
            Set(shortcut, "WorkingDirectory", Path.Combine(Target, "app"));
            Set(shortcut, "IconLocation", Path.Combine(Target, @"app\icon.ico"));
            shortcut.GetType().InvokeMember("Save", BindingFlags.InvokeMethod, null, shortcut, null);
        }

        using (RegistryKey key = Registry.CurrentUser.CreateSubKey(UninstallKey))
        {
            key.SetValue("DisplayName", Name);
            key.SetValue("DisplayVersion", "1.0");
            key.SetValue("DisplayIcon", Path.Combine(Target, @"app\icon.ico"));
            key.SetValue("InstallLocation", Target);
            key.SetValue("UninstallString", "\"" + copy + "\" /uninstall");
            key.SetValue("NoModify", 1, RegistryValueKind.DWord);
            key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
        }
        Process.Start(new ProcessStartInfo(Pythonw, "\"" + script + "\"") { UseShellExecute = false });
    }

    static void Set(object target, string property, string value)
    {
        target.GetType().InvokeMember(property, BindingFlags.SetProperty, null, target, new object[] { value });
    }

    static void Uninstall()
    {
        Stop();
        // put the Windows colours back if the charcoal theme is on
        string python = Path.Combine(Target, @"runtime\python.exe");
        if (File.Exists(python) && File.Exists(Path.Combine(Target, @"app\theme_backup.json")))
        {
            var start = new ProcessStartInfo(python, "-B -c \"import theme; theme.restore()\"")
                { UseShellExecute = false, CreateNoWindow = true };
            Process.Start(start).WaitForExit(10000);
        }
        foreach (string link in Shortcuts()) File.Delete(link);
        File.Delete(Path.Combine(Folder(Environment.SpecialFolder.Startup), "Desktop Studio Converter.lnk"));
        Registry.CurrentUser.DeleteSubKeyTree(UninstallKey, false);
        // this program may be running from the folder, so delete it a moment after we exit
        Process.Start(new ProcessStartInfo("cmd.exe", "/c ping -n 4 127.0.0.1 >nul & rmdir /s /q \"" + Target + "\"")
            { UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = Path.GetTempPath() });
    }
}
