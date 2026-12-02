// SPDX-License-Identifier: GPL-3.0-or-later
// Built twice: a setup with an embedded source payload, and a small installed launcher.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

[assembly: AssemblyTitle("Undead Knights Setup")]
[assembly: AssemblyDescription("Local game recompilation and asset installation")]
[assembly: AssemblyCompany("Undead Knights Recomp contributors")]
[assembly: AssemblyProduct("Undead Knights Windows Recompilation")]

internal static class App {
    internal static readonly JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 4 * 1024 * 1024 };
    internal static readonly string Home = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
    internal static readonly Dictionary<string, object> Channel = ResourceJson("channel.json");
    internal static readonly string DefaultState = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "UndeadKnightsRecomp");
    internal static Dictionary<string, object> ResourceJson(string name) {
        using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
        using (StreamReader reader = new StreamReader(stream)) return Json.Deserialize<Dictionary<string, object>>(reader.ReadToEnd());
    }
    internal static Dictionary<string, object> Read(string path) { return Json.Deserialize<Dictionary<string, object>>(File.ReadAllText(path)); }
    internal static string Text(Dictionary<string, object> value, string key) { return Convert.ToString(value[key]); }
    internal static string Option(string[] args, string name, string fallback) {
        int i = Array.IndexOf(args, name); return i >= 0 && i + 1 < args.Length ? args[i + 1] : fallback;
    }
    internal static string Quote(string value) {
        StringBuilder result = new StringBuilder("\""); int slashes = 0;
        foreach (char c in value) {
            if (c == '\\') { slashes++; continue; }
            if (c == '"') result.Append('\\', slashes * 2 + 1);
            else result.Append('\\', slashes);
            result.Append(c); slashes = 0;
        }
        return result.Append('\\', slashes * 2).Append('"').ToString();
    }
    internal static string Hash(string path) {
        using (SHA256 sha = SHA256.Create()) using (FileStream stream = File.OpenRead(path))
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }
    internal static bool ValidIso(string path, long size, string hash) {
        return File.Exists(path) && new FileInfo(path).Length == size && Hash(path) == hash;
    }
    internal static void NoLinks(string path) {
        for (DirectoryInfo part = new DirectoryInfo(Path.GetFullPath(path)); part != null; part = part.Parent) {
            try {
                if ((File.GetAttributes(part.FullName) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("Choose a path without links or junctions.");
            } catch(FileNotFoundException) { } catch(DirectoryNotFoundException) { }
        }
    }
    internal static void Extract(Stream input, string root) {
        NoLinks(root); Directory.CreateDirectory(root);
        string prefix = Path.GetFullPath(root).TrimEnd('\\') + "\\";
        HashSet<string> seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        using (ZipArchive zip = new ZipArchive(input, ZipArchiveMode.Read)) {
            long total = 0;
            foreach (ZipArchiveEntry entry in zip.Entries) {
                total += entry.Length;
                if (total > 2L * 1024 * 1024 * 1024 || entry.FullName.Contains("\\") || entry.FullName.Contains(":"))
                    throw new IOException("Invalid setup archive.");
                string target = Path.GetFullPath(Path.Combine(root, entry.FullName.Replace('/', '\\')));
                if (!target.StartsWith(prefix, StringComparison.OrdinalIgnoreCase) || !seen.Add(target))
                    throw new IOException("Invalid or repeated setup archive path.");
                NoLinks(target);
                if (entry.FullName.EndsWith("/")) Directory.CreateDirectory(target);
                else {
                    Directory.CreateDirectory(Path.GetDirectoryName(target));
                    using (Stream source = entry.Open()) using (FileStream output = new FileStream(target, FileMode.CreateNew)) source.CopyTo(output);
                }
            }
        }
    }
    internal static void RemoveWork(string root, string parent) {
        // Only a freshly generated, token-named setup workspace is eligible.
        string full = Path.GetFullPath(root), prefix = Path.GetFullPath(parent).TrimEnd('\\') + "\\";
        Guid token;
        if (!full.StartsWith(prefix, StringComparison.OrdinalIgnoreCase) || !Guid.TryParseExact(Path.GetFileName(full), "N", out token))
            throw new IOException("Refusing cleanup outside owned setup workspace.");
        NoLinks(root);
        if (Directory.Exists(root)) Directory.Delete(root, true);
    }
    [STAThread] static int Main(string[] args) {
        ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
        if (args.Contains("--selftest")) return SelfTest.Run(args);
        if (args.Contains("--check-release")) {
            try {
                Release release=Updates.Check(Option(args,"--installed-version",Text(Channel,"version"))).GetAwaiter().GetResult();
                File.WriteAllText(Path.Combine(Home,"release-probe.json"),Json.Serialize(new {available=release!=null,tag=release==null?null:release.Tag,sha256=release==null?null:release.Sha}));
                return 0;
            } catch(Exception ex) { File.WriteAllText(Path.Combine(Home,"release-probe.json"),Json.Serialize(new {error=ex.Message})); return 1; }
        }
        Application.EnableVisualStyles(); Application.SetCompatibleTextRenderingDefault(false);
#if !LAUNCHER
        if(args.Contains("--preview")) {
            using(var form=new SetupForm(args)) {
                form.StartPosition=FormStartPosition.Manual; form.Location=new Point(-10000,-10000); form.Show();
                using(var bitmap=new Bitmap(form.Width,form.Height)) { form.DrawToBitmap(bitmap,new Rectangle(0,0,form.Width,form.Height)); bitmap.Save(Path.Combine(Home,"setup-preview.png")); }
            }
            return 0;
        }
#endif
        try {
#if LAUNCHER
            Application.Run(new LauncherForm(args));
#else
            Application.Run(new SetupForm(args));
#endif
            return 0;
        } catch (Exception ex) { MessageBox.Show(ex.Message, "Undead Knights", MessageBoxButtons.OK, MessageBoxIcon.Error); return 1; }
    }
}

internal class Window : Form {
    protected Label Title, Status;
    protected ProgressBar Progress;
    protected TextBox Log;
    protected string CancelFile;
    protected bool Busy, Committing;
    protected Window(string title, string subtitle) {
        Text = title; ClientSize = new Size(920,550);
        FormBorderStyle=FormBorderStyle.FixedSingle; MaximizeBox=false;
        AutoScaleDimensions=new SizeF(96,96); AutoScaleMode=AutoScaleMode.Dpi;
        Font = new Font("Segoe UI", 10); BackColor = Color.FromArgb(24,27,33); ForeColor=Color.FromArgb(233,235,239);
        StartPosition = FormStartPosition.CenterScreen;
        Title = new Label { Text = title, Font = new Font("Segoe UI", 24, FontStyle.Bold), Location = new Point(28,22), AutoSize = true };
        Controls.Add(Title);
        Controls.Add(new Label { Text = subtitle, Location = new Point(30,76), Size = new Size(660,44), ForeColor=Color.FromArgb(167,175,189) });
        Status = new Label { Text = "Ready", Location = new Point(30,430), Size = new Size(660,44), AccessibleName="Installation status" }; Controls.Add(Status);
        Progress = new ProgressBar { Location = new Point(30,482), Size = new Size(660,6), AccessibleName="Installation progress" }; Controls.Add(Progress);
        Log = new TextBox { Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, Location = new Point(30,546), Size = new Size(660,150), Font = new Font("Consolas",9), Visible=false, AccessibleName="Setup details" }; Controls.Add(Log);
        FormClosing += (s,e) => {
            if (!Busy) return;
            e.Cancel = true;
            MessageBox.Show(Committing ? "Setup is finishing installation. Please wait." : "Use Cancel to stop setup, or close the game before closing this launcher.", Text);
        };
    }
    protected void ApplyTheme(Button primary) {
        foreach(Control control in Controls) {
            control.Left+=180;
            var button=control as Button;
            if(button!=null) {
                button.FlatStyle=FlatStyle.Flat; button.FlatAppearance.BorderColor=Color.FromArgb(76,84,99);
                button.BackColor=Color.FromArgb(40,46,57); button.ForeColor=ForeColor; button.Cursor=Cursors.Hand;
                if(button==primary) { button.BackColor=Color.FromArgb(140,42,55); button.FlatAppearance.BorderSize=0; button.Font=new Font(Font,FontStyle.Bold); }
            }
            var input=control as TextBox;
            if(input!=null) { input.BackColor=Color.FromArgb(34,39,48); input.ForeColor=ForeColor; input.BorderStyle=BorderStyle.FixedSingle; }
            var link=control as LinkLabel;
            if(link!=null) { link.LinkColor=Color.FromArgb(202,177,134); link.ActiveLinkColor=Color.White; }
        }
        var rail=new Panel { Location=Point.Empty, Size=new Size(180,720), BackColor=Color.FromArgb(16,18,23) };
        rail.Controls.Add(new Label { Text="UNDEAD\nKNIGHTS", Location=new Point(22,32), Size=new Size(150,80), Font=new Font("Georgia",19,FontStyle.Bold), ForeColor=Color.FromArgb(215,190,147) });
        rail.Controls.Add(new Label { Text="WINDOWS RECOMP", Location=new Point(24,119), Size=new Size(150,24), Font=new Font("Segoe UI",8,FontStyle.Bold), ForeColor=Color.FromArgb(141,150,165) });
        rail.Controls.Add(new Panel { Location=new Point(24,169), Size=new Size(40,3), BackColor=Color.FromArgb(170,54,66) });
        rail.Controls.Add(new Label { Text="YOUR GAME.\nBUILT LOCALLY.\n\nOriginal-speed play\nPatched graphics\nInstalled game assets", Location=new Point(24,203), Size=new Size(146,180), Font=new Font("Segoe UI",10), ForeColor=Color.FromArgb(171,180,195) });
        rail.Controls.Add(new Label { Text="EXPERIMENTAL\n"+App.Text(App.Channel,"version"), Location=new Point(24,475), Size=new Size(146,50), Font=new Font("Segoe UI",9), ForeColor=Color.FromArgb(141,150,165) });
        Controls.Add(rail);
        var details=new LinkLabel { Text="Show technical details", Location=new Point(210,510), AutoSize=true, LinkColor=Color.FromArgb(202,177,134) };
        details.Click+=(s,e)=> { Log.Visible=!Log.Visible; ClientSize=new Size(920,Log.Visible?720:550); details.Text=Log.Visible?"Hide technical details":"Show technical details"; };
        Controls.Add(details);
    }
    protected void UI(Action action) { if (!IsDisposed && IsHandleCreated) BeginInvoke(action); }
    protected void Line(string line) {
        if (line == null) return;
        if (line.StartsWith("UK_SETUP_EVENT ")) {
            try {
                var message = App.Json.Deserialize<Dictionary<string,object>>(line.Substring(15));
                Status.Text = App.Text(message,"message"); Progress.Value = Math.Max(0,Math.Min(100,Convert.ToInt32(message["percent"])));
                if (App.Text(message,"phase") == "commit") Committing = true;
            } catch (ArgumentException) { }
        }
        if (Log.TextLength > 60000) Log.Text = Log.Text.Substring(Log.TextLength - 30000);
        Log.AppendText(line + Environment.NewLine);
    }
    protected async Task<int> RunWorker(string project, IEnumerable<string> arguments, string logPath) {
        App.NoLinks(logPath);
        Directory.CreateDirectory(Path.GetDirectoryName(logPath));
        string cancel = Path.Combine(Path.GetDirectoryName(logPath), Guid.NewGuid().ToString("N") + ".cancel");
        var all = new List<string> { "-B", Path.Combine(project,"tools","setup_backend.py") }; all.AddRange(arguments); all.Add("--cancel-file"); all.Add(cancel);
        var info = new ProcessStartInfo(Path.Combine(project,"bootstrap","python","python.exe"), String.Join(" ",all.Select(App.Quote))) {
            WorkingDirectory = project, UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true
        };
        info.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
        using (var log = new StreamWriter(logPath, false, Encoding.UTF8) { AutoFlush = true })
        using (var process = new Process { StartInfo = info }) {
            CancelFile = cancel;
            object sync = new object();
            DataReceivedEventHandler receive = (s,e) => { if (e.Data != null) { lock(sync) log.WriteLine(e.Data); UI(() => Line(e.Data)); } };
            process.OutputDataReceived += receive; process.ErrorDataReceived += receive;
            try {
                process.Start();
                process.BeginOutputReadLine(); process.BeginErrorReadLine();
                await Task.Run(() => process.WaitForExit());
                return process.ExitCode;
            } finally { CancelFile = null; if (File.Exists(cancel)) File.Delete(cancel); }
        }
    }
}

internal sealed class SetupForm : Window {
    TextBox Iso, Destination;
    Button Browse, Choose, Install, Cancel;
    CheckBox Automatic;
    bool Verified, Finished, CancelRequested;
    int ValidationId;
    string State, Workspace;
    readonly Dictionary<string,object> Contract;
    internal SetupForm(string[] args) : base("Install Undead Knights", "Choose your Undead Knights (USA) ISO. Setup will compile the patched Windows game locally.") {
        Contract = App.ResourceJson("installer-contract.json");
        State = App.Option(args,"--state-root",App.DefaultState);
        Controls.Add(new Label { Text = "Game ISO", Location = new Point(30,126), AutoSize = true });
        Iso = new TextBox { Location = new Point(30,150), Size = new Size(552,28), Text = App.Option(args,"--iso","") }; Controls.Add(Iso);
        Browse = new Button { Text = "Browse…", Location = new Point(592,148), Size = new Size(98,31) }; Controls.Add(Browse);
        Browse.Click += (s,e) => { using (var dialog = new OpenFileDialog { Filter = "PSP ISO (*.iso)|*.iso|All files (*.*)|*.*", CheckFileExists = true }) if (dialog.ShowDialog(this) == DialogResult.OK) Iso.Text = dialog.FileName; };
        Controls.Add(new Label { Text = "Install location", Location = new Point(30,192), AutoSize = true });
        Destination = new TextBox { Location = new Point(30,216), Size = new Size(552,28), Text = App.Option(args,"--destination",Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","Undead Knights")) }; Controls.Add(Destination);
        Choose = new Button { Text = "Choose…", Location = new Point(592,214), Size = new Size(98,31) }; Controls.Add(Choose);
        Choose.Click += (s,e) => { using (var dialog = new FolderBrowserDialog { Description = "Choose an empty game folder or an existing Undead Knights installation", SelectedPath = Destination.Text }) if (dialog.ShowDialog(this) == DialogResult.OK) Destination.Text = dialog.SelectedPath; };
        Automatic = new CheckBox { Text = "Check for new releases when opening the game launcher", Location = new Point(30,258), Size = new Size(660,26) }; Controls.Add(Automatic);
        string preferences = Path.Combine(State,"settings.json");
        if (File.Exists(preferences)) {
            var existing = App.Read(preferences);
            Automatic.Checked = existing.ContainsKey("automatic_updates") && Convert.ToBoolean(existing["automatic_updates"]);
        }
        Controls.Add(new Label { Text = "First install downloads about 102 MB of verified build tools. Allow 8 GiB free.\nGame assets are installed locally. Keep your ISO for setup and future rebuilds.", Location = new Point(30,294), Size = new Size(660,52), Font = new Font("Segoe UI",9) });
        Install = new Button { Text = "Install", Enabled = false, Location = new Point(534,365), Size = new Size(156,42) }; Controls.Add(Install);
        Cancel = new Button { Text = "Cancel", Visible = false, Location = new Point(408,365), Size = new Size(116,42) }; Controls.Add(Cancel);
        Iso.TextChanged += async (s,e) => await ValidateIso();
        Install.Click += async (s,e) => { if (Finished) { Process.Start(new ProcessStartInfo(Path.Combine(Destination.Text,"UndeadKnights.exe")) { UseShellExecute = true }); Close(); } else await InstallGame(); };
        Cancel.Click += (s,e) => { if (Busy && !Committing && MessageBox.Show("Cancel this installation? Your existing game and saves will be retained.", Text, MessageBoxButtons.YesNo) == DialogResult.Yes) { CancelRequested=true; if (CancelFile != null) File.WriteAllText(CancelFile,"cancel"); Cancel.Enabled = false; Status.Text = "Cancel requested. Waiting for the current build step to finish safely."; } };
        Shown += async (s,e) => { if(!args.Contains("--preview")) await ValidateIso(); };
        var updates = new LinkLabel { Text="Check for updates", AutoSize=true, Location=new Point(30,380) };
        updates.Click += async (s,e) => { if(!Busy) await CheckNewSetup(); }; Controls.Add(updates);
        var remove = new LinkLabel { Text="Remove installed game", AutoSize=true, Location=new Point(185,380) };
        remove.Click += async (s,e) => { if(!Busy) await RemoveInstalledGame(); }; Controls.Add(remove);
        ApplyTheme(Install);
    }
    async Task RemoveInstalledGame() {
        if(MessageBox.Show("Remove the game from the selected install location?\nSaves, settings, unknown files and your ISO will be kept. Close the game and launcher first.",Text,MessageBoxButtons.YesNo,MessageBoxIcon.Question)!=DialogResult.Yes) return;
        string parent=Path.Combine(State,"staging"), workspace=Path.Combine(parent,Guid.NewGuid().ToString("N"));
        Busy=true; Committing=true; Install.Enabled=Browse.Enabled=Choose.Enabled=Iso.Enabled=Destination.Enabled=Automatic.Enabled=false;
        try {
            Status.Text="Preparing to remove the installed game...";
            await Task.Run(()=> { using(Stream payload=Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip")) App.Extract(payload,workspace); });
            int result=await RunWorker(workspace,new[] {"uninstall","--root",Path.GetFullPath(Destination.Text),"--state-root",Path.GetFullPath(State)},Path.Combine(State,"logs","uninstall.log"));
            if(result!=0) throw new IOException("Removal did not complete. Close the game/launcher and check technical details before retrying.");
            Finished=false; Install.Text="Install"; Status.Text="Game removed. Your saves, settings and original ISO were kept.";
        } catch(Exception ex) { Status.Text=ex.Message; Line(ex.ToString()); }
        finally {
            try { App.RemoveWork(workspace,parent); } catch(Exception ex) { Line("Temporary file cleanup: "+ex.Message); }
            Busy=false; Committing=false; Install.Enabled=Verified; Browse.Enabled=Choose.Enabled=Iso.Enabled=Destination.Enabled=Automatic.Enabled=true;
        }
    }
    async Task CheckNewSetup() {
        try {
            Release release = await Updates.Check(App.Text(App.Channel,"version"));
            if (IsDisposed || Disposing || Busy || Finished) return;
            if (release == null) { Status.Text = "No newer setup is available. Select your ISO to install."; return; }
            if (MessageBox.Show("Release " + release.Tag + " is available. Open its GitHub page?\nDownload and run setup yourself when ready.",Text,MessageBoxButtons.YesNo,MessageBoxIcon.Information) == DialogResult.Yes)
                Updates.OpenPage(release);
        } catch (Exception ex) { Line("Update check unavailable: " + ex.Message); }
    }
    async Task ValidateIso() {
        int id = ++ValidationId; Verified = false; Install.Enabled = false;
        string path = Iso.Text;
        if (String.IsNullOrWhiteSpace(path)) { Status.Text = "Select your game ISO to continue."; return; }
        Status.Text = "Checking game identity…";
        try {
            var pin = (Dictionary<string,object>)Contract["input_pin"]; var fingerprint = (Dictionary<string,object>)pin["iso"];
            bool valid = await Task.Run(() => App.ValidIso(path,Convert.ToInt64(fingerprint["size_bytes"]),App.Text(fingerprint,"sha256")));
            if (id != ValidationId) return;
            Verified = valid; Install.Enabled = valid && !Busy;
            Status.Text = valid ? "Undead Knights (USA) verified. Ready to install." : "This file does not match the supported Undead Knights (USA) image.";
        } catch (Exception ex) { if (id == ValidationId) Status.Text = "Cannot read ISO: " + ex.Message; }
    }
    async Task InstallGame() {
        if (!Verified || Busy) return;
        Busy = true; Committing = false; CancelRequested=false; Install.Enabled = false; Browse.Enabled = Choose.Enabled = Iso.Enabled = Destination.Enabled = Automatic.Enabled = false;
        Cancel.Visible = true; Cancel.Enabled = true;
        string parent = Path.Combine(State,"staging");
        try {
            App.NoLinks(State); Directory.CreateDirectory(parent);
            Workspace = Path.Combine(parent,Guid.NewGuid().ToString("N"));
            Status.Text = "Preparing setup files…";
            await Task.Run(() => { using (Stream payload = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip")) App.Extract(payload,Workspace); });
            if(CancelRequested) throw new OperationCanceledException("Installation canceled before compilation. Existing game and saves are unchanged.");
            var arguments = new List<string> { "install", "--iso", Path.GetFullPath(Iso.Text), "--destination", Path.GetFullPath(Destination.Text), "--state-root", Path.GetFullPath(State) };
            if (Automatic.Checked) arguments.Add("--automatic-updates");
            int result = await RunWorker(Workspace,arguments,Path.Combine(State,"logs","setup.log"));
            if (result != 0) {
                Cancel.Enabled=false; Committing=true;
                int recovery = await RunWorker(Workspace,new[] {"recover","--destination",Path.GetFullPath(Destination.Text),"--state-root",Path.GetFullPath(State)},Path.Combine(State,"logs","setup-recovery.log"));
                throw new IOException(recovery == 0 ? "Setup did not complete. Existing game and saves are preserved. Details: " + Path.Combine(State,"logs","setup.log") : "Setup did not complete. Rerun setup to recover any interrupted replacement. Recovery files and saves are retained. See " + Path.Combine(State,"logs","setup-recovery.log"));
            }
            Finished = true; Install.Text = "Open launcher"; Install.Enabled = true; Status.Text = "Installation complete. Your patched game is ready.";
        } catch (Exception ex) { Status.Text = ex.Message; Line(ex.ToString()); }
        finally {
            Busy = false; Committing = false; Cancel.Visible = false;
            if (Workspace != null && Directory.Exists(Workspace)) {
                try { App.RemoveWork(Workspace,parent); } catch (Exception ex) { Line("Temporary build cleanup: " + ex.Message); }
            }
            if (!Finished) { Install.Enabled = Verified; Browse.Enabled = Choose.Enabled = Iso.Enabled = Destination.Enabled = Automatic.Enabled = true; }
        }
    }
}

internal sealed class Release {
    internal string Url, Sha, Tag;
    internal long Size;
}
internal static class Updates {
    sealed class TimedClient : WebClient {
        protected override WebRequest GetWebRequest(Uri address) {
            WebRequest request = base.GetWebRequest(address); request.Timeout=15000;
            var http=request as HttpWebRequest; if(http != null) http.ReadWriteTimeout=15000;
            return request;
        }
    }
    internal static Version StableVersion(string tag) {
        string value = tag.StartsWith("v",StringComparison.Ordinal) ? tag.Substring(1) : tag;
        if (!System.Text.RegularExpressions.Regex.IsMatch(value,@"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")) throw new IOException("Only stable x.y.z release tags are supported.");
        return new Version(value);
    }
    internal static Release Parse(string json, string installed, string repository, string assetName, bool includeExperimental=false) {
        var value = App.Json.Deserialize<Dictionary<string,object>>(json);
        if (Convert.ToBoolean(value["draft"]) || (Convert.ToBoolean(value["prerelease"]) && !includeExperimental)) return null;
        string tag = App.Text(value,"tag_name");
        if (StableVersion(tag) <= StableVersion(installed)) return null;
        Release match = null;
        foreach (object item in (IEnumerable)value["assets"]) {
            var asset = (Dictionary<string,object>)item;
            if (App.Text(asset,"name") != assetName) continue;
            if (match != null) throw new IOException("Release contains duplicate setup assets.");
            string sha = asset.ContainsKey("digest") ? App.Text(asset,"digest") : "";
            string url = App.Text(asset,"browser_download_url");
            string expected = "https://github.com/" + repository + "/releases/download/" + Uri.EscapeDataString(tag) + "/" + assetName;
            long size = Convert.ToInt64(asset["size"]);
            if (!System.Text.RegularExpressions.Regex.IsMatch(sha,@"^sha256:[a-fA-F0-9]{64}$") || url != expected || size < 1 || size > 256L*1024*1024)
                throw new IOException("Release setup URL, size or SHA-256 digest is invalid.");
            match = new Release { Url = url, Sha = sha.Substring(7).ToLowerInvariant(), Tag = tag, Size = size };
        }
        if (match == null) throw new IOException("The new release has no verified Windows setup asset.");
        return match;
    }
    internal static WebClient Client() {
        var client = new TimedClient(); client.Headers["User-Agent"] = "UndeadKnightsRecomp-Setup/" + App.Text(App.Channel,"version");
        client.Headers["Accept"] = "application/vnd.github+json"; client.Headers["X-GitHub-Api-Version"] = "2026-03-10"; return client;
    }
    internal static async Task<Release> Check(string version) {
        using (var client = Client()) {
            string repository = App.Text(App.Channel,"repository");
            string json = await Task.Run(() => client.DownloadString("https://api.github.com/repos/" + repository + "/releases?per_page=100"));
            return SelectFeed(json,version,repository,App.Text(App.Channel,"asset_name"),App.Text(App.Channel,"release_channel")=="experimental");
        }
    }
    internal static Release SelectFeed(string json,string installed,string repository,string assetName,bool includeExperimental) {
        var values=App.Json.Deserialize<object[]>(json);
        Dictionary<string,object> newest=null; Version current=StableVersion(installed);
        foreach(object item in values) {
            var value=(Dictionary<string,object>)item;
            if(Convert.ToBoolean(value["draft"]) || (Convert.ToBoolean(value["prerelease"]) && !includeExperimental)) continue;
            Version candidate;
            try { candidate=StableVersion(App.Text(value,"tag_name")); } catch(IOException) { continue; } catch(ArgumentException) { continue; } catch(OverflowException) { continue; }
            if(candidate>current) { current=candidate; newest=value; }
        }
        return newest==null ? null : Parse(App.Json.Serialize(newest),installed,repository,assetName,includeExperimental);
    }
    internal static void OpenPage(Release release) {
        string url="https://github.com/" + App.Text(App.Channel,"repository") + "/releases/tag/" + Uri.EscapeDataString(release.Tag);
        Process.Start(new ProcessStartInfo(url) { UseShellExecute=true });
    }

}

internal sealed class LauncherForm : Window {
    Button Play, UpdateButton, Uninstall;
    CheckBox Automatic;
    Dictionary<string,object> Marker;
    string State;
    bool CheckingUpdates;
    internal LauncherForm(string[] args) : base("Undead Knights", "Windows recompilation · current graphics, performance and narration fixes") {
        Marker = App.Read(Path.Combine(App.Home,"installation.json"));
        if (App.Text(Marker,"app_id") != "UndeadKnightsRecomp") throw new IOException("Installation identity is invalid.");
        State = App.Text(Marker,"state_root");
        Controls.Add(new Label { Text = "Installed setup " + App.Text(Marker,"version") + "\n" + App.Home + "\n\nSaves and settings: " + State, Location = new Point(30,130), Size = new Size(660,96) });
        Play = new Button { Text = "Play", Location = new Point(30,246), Size = new Size(180,44) }; Controls.Add(Play);
        UpdateButton = new Button { Text = "Check for updates", Location = new Point(226,246), Size = new Size(210,44) }; Controls.Add(UpdateButton);
        Uninstall = new Button { Text = "Open game folder", Location = new Point(452,246), Size = new Size(150,44) }; Controls.Add(Uninstall);
        Automatic = new CheckBox { Text = "Check for updates automatically", Location = new Point(30,306), Size = new Size(570,28) }; Controls.Add(Automatic);
        var settings = Settings(); Automatic.Checked = settings.ContainsKey("automatic_updates") && Convert.ToBoolean(settings["automatic_updates"]);
        Automatic.CheckedChanged += (s,e) => { try { var current = Settings(); current["automatic_updates"] = Automatic.Checked; SaveSettings(current); } catch (Exception ex) { Status.Text = "Unable to save update preference: " + ex.Message; } };
        Play.Click += async (s,e) => await PlayGame(); UpdateButton.Click += async (s,e) => await CheckUpdates(false);
        Uninstall.Click += (s,e) => Process.Start(new ProcessStartInfo(App.Home) { UseShellExecute=true });
        Shown += async (s,e) => { if(args.Contains("--uninstall")) MessageBox.Show("Close this launcher, open the new setup, select this install folder and choose Remove installed game.",Text); else if (Automatic.Checked) await CheckUpdates(true); };
        Status.Text = "Ready to play using installed assets. The ISO is needed only for setup/rebuilds.";
        ApplyTheme(Play);
    }
    Dictionary<string,object> Settings() { string path = Path.Combine(State,"settings.json"); return File.Exists(path) ? App.Read(path) : new Dictionary<string,object>(); }
    void SaveSettings(Dictionary<string,object> value) {
        App.NoLinks(State); Directory.CreateDirectory(State);
        string path = Path.Combine(State,"settings.json"), temporary = path + ".launcher.partial";
        App.NoLinks(path); App.NoLinks(temporary);
        File.WriteAllText(temporary,App.Json.Serialize(value));
        if (File.Exists(path)) File.Replace(temporary,path,null); else File.Move(temporary,path);
    }
    void EnabledControls(bool enabled) { Play.Enabled = Uninstall.Enabled = Automatic.Enabled = enabled; UpdateButton.Enabled = enabled && !CheckingUpdates; }
    async Task PlayGame() {
        Busy = true; EnabledControls(false); Status.Text = "Verifying the game and starting…";
        try { int exit = await RunWorker(App.Home,new[] {"play"},Path.Combine(State,"logs","launcher.log")); Status.Text = exit == 0 ? "Game closed normally." : "Game did not complete normally. See " + Path.Combine(State,"logs","game.log"); }
        catch (Exception ex) { Status.Text = ex.Message; Line(ex.ToString()); }
        finally { Busy = false; EnabledControls(true); }
    }
    async Task CheckUpdates(bool automatic) {
        if (Busy || CheckingUpdates) return;
        CheckingUpdates=true; UpdateButton.Enabled=false;
        try {
            Release release=await Updates.Check(App.Text(Marker,"version"));
            if(IsDisposed || Disposing || Busy) return;
            Status.Text=release==null ? "No newer release is available." : "A new release is available: " + release.Tag;
            if(release!=null && MessageBox.Show("Open the GitHub page for " + release.Tag + "?\nDownload and run setup yourself. Keep your ISO for rebuilding.",Text,MessageBoxButtons.YesNo)==DialogResult.Yes) Updates.OpenPage(release);
        } catch(Exception ex) { if(!IsDisposed) { Status.Text="Updates unavailable. Offline play is still available."; Line(ex.Message); } }
        finally { CheckingUpdates=false; if(!IsDisposed && !Busy) EnabledControls(true); }
    }
}

internal static class SelfTest {
    internal static int Run(string[] args) {
        // Actual UI gate is tested by the shared full-image validator, while
        // release fixtures exercise the same parser used for network responses.
        var results = new List<string>(); int failures = 0;
        Action<string,Action> test = (label,body) => { try { body(); results.Add("PASS " + label); } catch(Exception ex) { failures++; results.Add("FAIL " + label + ": " + ex.Message); } };
        Action<bool> require = value => { if (!value) throw new Exception("assertion failed"); };
        test("No direct native interop in installer assembly",()=> {
            foreach(Type type in Assembly.GetExecutingAssembly().GetTypes())
                foreach(MethodInfo method in type.GetMethods(BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Static|BindingFlags.Instance|BindingFlags.DeclaredOnly))
                    require((method.Attributes & MethodAttributes.PinvokeImpl)==0);
        });
        test("Windows command quoting",() => { require(App.Quote("a\\") == "\"a\\\\\""); require(App.Quote("a\"b") == "\"a\\\"b\""); });
        test("Missing ISO rejected",() => require(!App.ValidIso(Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N")),1,new String('a',64))));
        test("Same-size changed ISO rejected",() => {
            string path = Path.Combine(App.Home,"selftest-input.tmp");
            try { File.WriteAllText(path,"aaaa"); string expected=App.Hash(path); require(App.ValidIso(path,4,expected)); File.WriteAllText(path,"bbbb"); require(!App.ValidIso(path,4,expected)); }
            finally { if(File.Exists(path)) File.Delete(path); }
        });
#if !LAUNCHER
        string selectedIso = App.Option(args,"--iso","");
        if (selectedIso != "") test("Actual supported ISO accepted",() => {
            var contract = App.ResourceJson("installer-contract.json");
            var pin = (Dictionary<string,object>)contract["input_pin"]; var fingerprint=(Dictionary<string,object>)pin["iso"];
            require(App.ValidIso(selectedIso,Convert.ToInt64(fingerprint["size_bytes"]),App.Text(fingerprint,"sha256")));
        });
#endif
        string repo = App.Text(App.Channel,"repository"), name = App.Text(App.Channel,"asset_name");
        Func<string,string,string,string> fixture = (tag,sha,url) => App.Json.Serialize(new {draft=false,prerelease=false,tag_name=tag,assets=new[] {new { name=name,digest=sha,browser_download_url=url,size=1234}}});
        string url1 = "https://github.com/" + repo + "/releases/download/v1.2.3/" + name, digest = "sha256:" + new String('a',64);
        test("Verified newer update accepted",() => require(Updates.Parse(fixture("v1.2.3",digest,url1),"0.1.0",repo,name).Size == 1234));
        test("Equal version ignored",() => require(Updates.Parse(fixture("v1.2.3",digest,url1),"1.2.3",repo,name) == null));
        test("Missing digest refused",() => { try { Updates.Parse(fixture("v1.2.3","",url1),"0.1.0",repo,name); } catch(IOException) { return; } throw new Exception("accepted"); });
        test("Foreign download refused",() => { try { Updates.Parse(fixture("v1.2.3",digest,"https://example.com/setup.exe"),"0.1.0",repo,name); } catch(IOException) { return; } throw new Exception("accepted"); });
        test("Prerelease tag refused",() => { try { Updates.StableVersion("v1.2.3-rc1"); } catch(IOException) { return; } throw new Exception("accepted"); });
        string experimental=fixture("v2.0.0",digest,"https://github.com/"+repo+"/releases/download/v2.0.0/"+name).Replace("\"prerelease\":false","\"prerelease\":true");
        test("Stable policy excludes experimental releases",()=>require(Updates.Parse(experimental,"0.1.0",repo,name)==null));
        test("Experimental policy accepts verified prerelease",()=>require(Updates.Parse(experimental,"0.1.0",repo,name,true).Tag=="v2.0.0"));
        test("Release feed chooses newest numeric version",()=>require(Updates.SelectFeed("["+fixture("v1.2.3",digest,url1)+","+experimental+"]","0.1.0",repo,name,true).Tag=="v2.0.0"));
        test("Draft releases are excluded",()=>require(Updates.SelectFeed("["+experimental.Replace("\"draft\":false","\"draft\":true")+"]","0.1.0",repo,name,true)==null));
        test("Experimental digest refusal",()=>{try {Updates.SelectFeed("["+experimental.Replace(digest,"")+"]","0.1.0",repo,name,true);} catch(IOException) {return;} throw new Exception("accepted");});
        test("Archive traversal refused",() => { string root = Path.Combine(Path.GetTempPath(),"uk-selftest-" + Guid.NewGuid().ToString("N")); try { using (var memory = new MemoryStream()) { using (var zip = new ZipArchive(memory,ZipArchiveMode.Create,true)) zip.CreateEntry("../outside"); memory.Position=0; try { App.Extract(memory,root); } catch(IOException) { return; } throw new Exception("accepted"); } } finally { if(Directory.Exists(root)) Directory.Delete(root,true); } });
        string reportPath = Path.Combine(App.Home,"selftest-results.txt"); File.WriteAllLines(reportPath,results); return failures == 0 ? 0 : 1;
    }
}
