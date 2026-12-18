# Open the Web UI from Windows on Your LAN

Once set up, open the Pi's configured address in a Windows browser and sign in. You do
**not** need a development checkout or an SSH tunnel to use the browser. The web UI
and Caddy run as services on the Pi. With [temporary access](WEB_ACCESS.md), first
open a window over SSH; with always-on access, the web service starts at boot.
Caddy stays running in either mode.

**Choose your connection:** follow the numbered steps below for recommended
HTTPS. Each computer must trust your Pi's local CA. For access without certificate
installation, use [optional trusted-LAN HTTP](#optional-http-on-a-trusted-lan);
passwords, session cookies, and uploads are then unencrypted.

This guide uses **`jukebox.local` as an example**, not an automatic alias. Your
Pi may already have a different hostname. Do not rename a working Pi just to
follow this example. Use your actual hostname consistently in every step.

## HTTPS Setup Checkpoints

Follow these once, in order. Do not continue past a failed check:

1. **Web service:** already working and active during configuration.
2. **Local name and network:** Windows resolves the Pi; the trusted subnet is known.
3. **Caddy installation:** its command and systemd unit both exist.
4. **HTTPS configuration:** validated and applied, not merely saved.
5. **Certificate trust:** the running service's public CA is verified and trusted.
6. **Browser test:** HTTPS works without warnings.

Use the [settings table](SETUP.md#where-settings-belong) if you are unsure where
to run a command or edit a value. Only Caddy faces the LAN; Python stays on the
Pi's loopback interface.

## Before Enabling LAN Access

If your Pi uses the older root-run shutdown service, first follow
[Shutdown migration](SHUTDOWN_MIGRATION.md). Otherwise, a user who can modify
its application files or virtual environment can gain root on restart. Also
review existing broad passwordless sudo rules and restrict writable permissions.
The new code does **not** change an installed service or sudo configuration until
you explicitly carry out the migration.

## 1. Check the Existing Web Service and Resources

**Pi ? connect over SSH:**

```bash
hostname
hostname -I
systemctl status pi-jukebox-web.service --no-pager
free -h
```

Note the hostname and addresses privately: if the hostname says `jukebox`, try
`jukebox.local`. The address output can include multiple interfaces. If the web
unit is not loaded, install it via [Web UI](WEB_UI.md#4-enable-automatic-startup).
If you selected timed access and it is closed, open a longer window for setup:

```bash
cd "$HOME/jukebox"
bash scripts/web-access.sh open 120
systemctl status pi-jukebox-web.service --no-pager
```

Do not run `open` if using always-on mode or if a window is already active.
**Expected:** the service remains `active (running)` during the test. If a
timed window expires while you configure Caddy, open another one before testing.
The `Memory:` line shows its
current usage and may show a peak. The configured 384 MiB service limit and
320 MiB temporary-filesystem limit are maximums, **not reserved memory**.
Recheck during an upload. Caddy adds a separate process and its own RAM usage;
we cannot predict the actual total without measuring your Pi.

## 2. Check the Hostname from Windows

**Windows PowerShell:** replace the example name with the hostname from step 1:

```powershell
ping -4 jukebox.local
```

A line showing the hostname and an IP address means Windows resolved the name.
Compare that address with the Pi's LAN address from step 1. Replies also confirm
ping connectivity; timeouts alone do not mean name resolution failed. If Windows
cannot find the host, check both devices are on the same Wi-Fi and mDNS is
available. For connectivity failures, also check client isolation. On the Pi,
`systemctl status avahi-daemon --no-pager`
can help. See [Raspberry Pi remote-access guidance](https://www.raspberrypi.com/documentation/computers/remote-access.html).
Do not proceed until the hostname resolves to your Pi.

Other mDNS-capable computers on the same LAN can usually resolve the same
`.local` name if the Pi advertises it and the network permits multicast.
Test from each computer; a successful test on one does not verify the others.
A Windows hosts-file entry applies only to that computer. Each HTTPS client
also needs to trust the Pi's public CA as described in step 5.

### Why Another Computer Can Resolve the Name

The Pi's hostname was set in the OS, usually when flashing. On a typical
Raspberry Pi OS installation, Avahi advertises that name using **multicast DNS
(mDNS)**. A computer can ask the local network for `jukebox.local`, and the Pi
answers with its address. No manual entry on every computer is normally needed.
This discovery is local to the network; guest Wi-Fi or blocked multicast can
prevent it. Existing router DNS or hosts-file entries can also resolve a name.

SSH key installation did not create this name, and Caddy does not register it.
The `jukebox-pi` entry in `~/.ssh/config` is an **SSH-only shortcut**.

### Find the Trusted Network Prefix

**Pi:** list interface addresses and routes without a scope filter:

```bash
ip -4 -br address
ip -4 route show
```

Example address and route lines (documentation addresses, not your network):

```text
wlan0 UP 192.0.2.40/24
192.0.2.0/24 dev wlan0 proto kernel scope link src 192.0.2.40
```

Copy the route's **whole network prefix**, such as `192.0.2.0/24`, including `/24`.
Do not use only `192.0.2.0`, the Pi address after `src`, or your computer's
individual address. The suffix is the prefix length: use the value your route
or interface actually reports, not an assumed `/24`. Caddy checks the connecting client's
address against this range, so it must include your trusted Windows PC.

Note **your own** Wi-Fi network range and use it in step 4. If multiple
interfaces are listed, choose the trusted network shared with your computer.
Do not publish this output.

If no subnet route is listed, use the LAN interface's address and prefix length.
For `192.0.2.40/24`, the network is `192.0.2.0/24`. For a different prefix length,
calculate the network instead of merely replacing the last octet. This optional
command only calculates a value; replace the example address/prefix with yours:

```bash
python3 -c 'import ipaddress; print(ipaddress.ip_interface("192.0.2.40/24").network)'
```

`hostname -I` does not show prefix lengths, so its output alone is insufficient.
The older `ip -4 route show scope link` command can return nothing because of
its filter; that is not a reason to change working network settings.

### Optional Custom Name

To use the exact name `jukebox.local` when the Pi has another hostname, configure
a local DNS/hosts entry pointing that name to the Pi. For a Windows-only shortcut,
an administrator can edit `C:\Windows\System32\drivers\etc\hosts`, adding a line
with the **actual Pi IPv4 address**, followed by `jukebox.local`. Reserve that
address in the router so it stays stable. This changes Windows name resolution;
it does not rename the Pi. Never publish your actual address or hosts file.

## 3. Install Caddy and Back Up Existing Configuration

**Pi:**

```bash
sudo apt-get update && sudo apt-get install caddy
```

If a package changelog opens in a viewer showing `(END)`, press `q` to leave
the viewer, then let installation finish. Do not cancel with `Ctrl+C`. Confirm
installation if asked. If prompted about an existing `/etc/caddy/Caddyfile`,
choose **keep the currently installed version** (usually `N`) to preserve
configuration you have already edited.

**Check installation before continuing:**

```bash
caddy version
systemctl status caddy --no-pager
```

**Expected:** a Caddy version and a service with `Loaded: loaded`. If you see
`command not found` or `Unit caddy.service could not be found`, stop here: the
package is not fully installed. Rerun the installation command above and read
any errors. If APT specifically reports interrupted `dpkg`, run
`sudo dpkg --configure -a`, then retry. Never delete package-manager lock files.
If the service is loaded but failed, inspect
`sudo journalctl -u caddy -n 50 --no-pager` before continuing.

After installation succeeds, back up the existing application configuration:

```bash
cd "$HOME/jukebox"
umask 077
cp -p -n .web.env "$HOME/.web.env.before-https.$(date +%Y%m%d_%H%M%S)"
sudo cp -p -n /etc/caddy/Caddyfile "$HOME/Caddyfile.before-jukebox.$(date +%Y%m%d_%H%M%S)"
```

The `.web.env` backup contains secrets: keep it private. These commands do not
regenerate the existing password or overwrite your music or mappings. If Caddy
already hosts other sites, preserve their configuration; add a site block rather
than replacing the file.

## 4. Configure Loopback Web and HTTPS Proxy

**Pi:** edit the existing `.web.env`:

```bash
vi "$HOME/jukebox/.web.env"
```

In `vi`, press `i` to edit; use **Esc**, `:wq`, **Enter** to save and exit.
Use **Esc**, `:q!`, **Enter** to discard changes.

Leave the password hash and session secret unchanged. Change the existing lines
below rather than adding conflicting duplicates. Replace `jukebox.local` with the
hostname that worked in step 2:

```bash
JUKEBOX_WEB_BIND=127.0.0.1
JUKEBOX_WEB_ALLOWED_HOSTS=localhost,127.0.0.1,jukebox.local
JUKEBOX_WEB_SECURE_COOKIE=1
JUKEBOX_WEB_TRUST_PROXY=1
JUKEBOX_WEB_ALLOW_HTTP_LAN=0
```

Python stays on loopback; Caddy handles HTTPS. Do not share or screenshot `.web.env`.

Edit Caddy's configuration as administrator:

```bash
sudo vi /etc/caddy/Caddyfile
```

Add the following site block (also available in [Caddyfile.example](Caddyfile.example)).
Replace **both** `jukebox.local` and the documentation-only `192.0.2.0/24`
subnet with the values from step 2:

```caddyfile
https://jukebox.local {
    tls internal
    @not_lan not remote_ip 192.0.2.0/24 127.0.0.1 ::1 fe80::/10
    respond @not_lan 403
    reverse_proxy 127.0.0.1:8080
}
```

If the file already has other sites, keep them. This accepts the specified IPv4
subnet, loopback, and IPv6 link-local clients; other clients receive `403`.
It is **not** a substitute for a host/router firewall. If your Wi-Fi network
range changes, update the Caddyfile and firewall rules too.

Validate **before** restarting anything:

```bash
sudo -H -u caddy caddy validate --config /etc/caddy/Caddyfile &&
sudo systemctl enable --now caddy &&
sudo systemctl restart caddy
```

The `&&` operators stop the sequence if a command fails. If any command fails,
correct that error before continuing. Validation uses the packaged service account so any
provisioned CA files use that account's storage, not root's separate home.
After validation and Caddy startup succeed, reload the changed web settings
using **one** of the following modes:

**Pi — timed access:**

```bash
cd "$HOME/jukebox"
bash scripts/web-access.sh close &&
bash scripts/web-access.sh open 120
```

**Pi — always-on access:**

```bash
sudo systemctl restart pi-jukebox-web.service
```

Then check both services:

```bash
systemctl status pi-jukebox-web.service caddy --no-pager
```

**Expected:** both services remain active. Caddy listens on network interfaces by
default. Restrict inbound access to trusted LAN clients with your host/router
firewall, including IPv6, and do not forward ports from the internet. If another
service already uses ports 80 or 443, resolve that conflict before continuing.

## 5. Trust the Local Certificate on Windows

Caddy's `tls internal` creates a private local certificate authority (CA). Each
computer needs its **public root certificate** once. Trusting a CA is a security
decision: only trust the one from your own Pi, only on devices you control, and
remove it if you no longer need it. The CA private key stays on the Pi.

**Pi:** first locate the public certificate:

```bash
sudo find /var/lib/caddy -type f -name root.crt
```

If this prints nothing, stop: Caddy may not have started the HTTPS site, or its
service may use a different storage location. Check its service and recent logs:

```bash
systemctl status caddy --no-pager -l
sudo journalctl -u caddy -n 50 --no-pager
systemctl show caddy -p User -p Environment -p ExecStart --no-pager
```

If the logs show only an HTTP server, with `server is listening only on the HTTP
port` and no HTTPS site, you may still be serving the default HTTP configuration.
An active service alone does not confirm HTTPS is configured. Return to step 4,
add the HTTPS site block, and validate and apply it before searching again.
Restarting an unchanged HTTP-only configuration will not fix this. The warning
can also belong to a separate HTTP site, so check the whole configuration.

Also check that the site in `/etc/caddy/Caddyfile` uses `tls internal` and was
applied as described in step 4. Redact addresses, names, and secrets before
sharing logs. Do not generate or trust an unrelated certificate just to proceed:
the certificate must belong to the running Caddy service's local CA. If there
are multiple results or the service uses custom storage, identify the correct
CA before continuing.

Once the running service's CA is located, copy only its public certificate.
The command below assumes the standard path; replace it with the verified path
if your service uses a different location:

```bash
sudo install -m 644 /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt \
    "$HOME/jukebox-root.crt"
sha256sum "$HOME/jukebox-root.crt"
```

**Computer ? WSL:** from a directory you can open in Windows (for example your
repository, where `*.crt` is ignored):

```bash
scp jukebox-pi:jukebox-root.crt ./jukebox-root.crt
sha256sum ./jukebox-root.crt
explorer.exe .
```

Compare the two SHA-256 values; they must match. This checks the copied file;
verify SSH host identity through a trusted channel as described in setup. In
Windows Explorer, open `jukebox-root.crt`, choose **Install Certificate** >
**Current User** > **Place all certificates in the following store** >
**Trusted Root Certification Authorities**. Confirm the Windows warning only
if it is the certificate you obtained from your Pi. Some managed computers may
block this; ask their administrator rather than weakening browser security.
See [Microsoft's certificate-manager guidance](https://learn.microsoft.com/en-us/dotnet/framework/wcf/feature-details/how-to-view-certificates-with-the-mmc-snap-in).

Never copy `root.key`, a Pi private key, `.web.env`, or the Caddy data directory
to Windows. If the certificate is replaced on the Pi, trust must be reviewed again.

## 6. Test and Use

**Windows browser:** open `https://jukebox.local` (or the hostname you configured).
There should be **no certificate warning**. Log in, browse music, upload a small
test file to a test folder, and check a card assignment. After a reboot, check
playback and Caddy. For timed access, open another window before testing the URL;
the web service intentionally does not start at boot.

Use the [deployment acceptance checklist](DEPLOYMENT.md#acceptance-checklist)
to verify service stability, loopback binding, authentication, uploads, RFID,
and reboot persistence. The `/health` page alone does not test hardware.

If DNS works but the browser receives `403`, check the configured Wi-Fi subnet.
Your client may instead be using a globally routable IPv6 address. Add only the
actual trusted LAN IPv6 subnet to the Caddy matcher and firewall, or use a local
DNS entry resolving the hostname to the Pi's IPv4 address. Do not remove
restrictions blindly. If the browser warns about the
certificate, check the hostname, public CA trust, and system time; do not bypass it.

The proxy is HTTPS-only for management. With secure cookies enabled, the old
plain-HTTP SSH tunnel URL will not keep you logged in; use the HTTPS URL.

## 7. Roll Back to SSH-Tunnel Access

If HTTPS does not work, on the Pi stop Caddy **only if it is not serving other
sites**, then restore the backed-up `.web.env`:

```bash
sudo systemctl stop caddy
# Find your backup without printing its contents:
ls -l "$HOME"/.web.env.before-https.*
# Replace BACKUP_TIMESTAMP with the backup created in step 3.
cp -p "$HOME/.web.env.before-https.BACKUP_TIMESTAMP" "$HOME/jukebox/.web.env"
```

If Caddy serves other sites, remove only the jukebox site block and reload Caddy
instead of stopping it. In timed mode, close and reopen the window as in step 4;
in always-on mode, restart the web service as in step 4. After restoring the
original loopback settings, use the
[SSH tunnel](WEB_UI.md#2-open-it-securely-on-your-computer). Uninstall the local
CA from Windows if it is no longer used.

## Optional HTTP on a Trusted LAN

Use this only when the Pi and clients are on your trusted main LAN, not guest
Wi-Fi or a shared network. HTTP has no transport encryption: a web password and
Wi-Fi password do not prevent interception of passwords, sessions, or uploads.
An attacker who can intercept traffic can also alter responses or hijack a
session, not merely read a password.
Keep firewall restrictions and guest isolation; never forward router ports.
A subnet allowlist is not encryption and cannot distinguish SSIDs bridged into
the same subnet.

Complete the service, name/network, and Caddy checks in steps 1–3 first. No CA
trust installation is needed on clients. Do not regenerate existing web secrets.

### A. Back Up and Change Web Settings

**Pi:**

```bash
cd "$HOME/jukebox"
umask 077
cp -p -n .web.env "$HOME/.web.env.before-http.$(date +%Y%m%d_%H%M%S)"
sudo cp -p -n /etc/caddy/Caddyfile "$HOME/Caddyfile.before-http.$(date +%Y%m%d_%H%M%S)"
vi .web.env
```

Keep both backups private. Change existing settings, leaving secrets unchanged:

```bash
JUKEBOX_WEB_BIND=127.0.0.1
JUKEBOX_WEB_ALLOWED_HOSTS=localhost,127.0.0.1,jukebox.local,192.0.2.40
JUKEBOX_WEB_SECURE_COOKIE=0
JUKEBOX_WEB_TRUST_PROXY=0
JUKEBOX_WEB_ALLOW_HTTP_LAN=1
```

Replace the example hostname and documentation-only IP with your values.
Preserve other intentionally allowed hosts. Python still listens only on
loopback. HTTPS-proxy mode must be off because it requires secure cookies.

### B. Replace Only the Jukebox Caddy Site

**Pi:** run `sudo vi /etc/caddy/Caddyfile`. Replace the jukebox HTTPS block with:

```caddyfile
http://jukebox.local, http://192.0.2.40 {
    @not_lan not remote_ip 192.0.2.0/24 127.0.0.1 ::1 fe80::/10
    respond @not_lan "Access is limited to the trusted LAN." 403
    reverse_proxy 127.0.0.1:8080
}
```

Replace the hostname, IP, and subnet with verified local values. Keep other
sites unchanged. Explicit `http://` disables automatic HTTPS for this site;
remove its `tls internal` line. Do not disable HTTPS globally.

**Pi:**

```bash
sudo -H -u caddy caddy validate --config /etc/caddy/Caddyfile &&
sudo systemctl reload caddy
```

Stop if any command fails. Apply the changed web settings using the correct
timed/always-on commands in step 4. Playback, music, and mappings are unchanged.

### C. Test from Each Computer

**Windows PowerShell:** replace the example name:

```powershell
Test-NetConnection jukebox.local -Port 80
curl.exe --noproxy "*" -4 -i --connect-timeout 5 --max-time 15 http://jukebox.local/health
```

**Expected:** `TcpTestSucceeded : True`, HTTP `200`, and `{"ok":true}`.
Open `http://jukebox.local`, sign in, and try a small upload. Other PCs need
only network/name resolution and the web password, not SSH access.

If the port diagnostic fails but a later curl request returns `200`, the later
HTTP request succeeded; the tests made separate connection attempts. Repeat
actual HTTP requests and test the browser before changing firewall or Wi-Fi
settings. A timeout followed by successes is not a fully passing reliability
check, and `/health` does not verify uploads or hardware.

The browser's “Not secure” label is expected for HTTP. If it remembers HSTS and
upgrades the hostname to HTTPS, test the explicit HTTP IP address configured
above; private browsing does not reliably clear HSTS. Do not bypass certificate
warnings. Follow the [acceptance checklist](DEPLOYMENT.md#acceptance-checklist),
using HTTP for its connection check.

To return to HTTPS, restore the matching configuration backups, validate, and
apply them. Do not delete Caddy's CA files. HTTPS without per-PC CA installation
requires a publicly trusted certificate for a registered domain, not `.local`;
DNS validation can support that without exposing the app to the internet.

## Intermittent SSH or Wi-Fi

If SSH works after a delay but fails again while idle, pause deployment.
First compare a new SSH connection with the Pi's current listener and Wi-Fi
state. **Pi, in an existing SSH session:**

```bash
ss -ltn 'sport = :22'
iw dev wlan0 get power_save
```

An active listener does not prove the network is reachable. Power saving being
on is a clue, not proof of the cause. For a reversible runtime test:

```bash
sudo iw dev wlan0 set power_save off
iw dev wlan0 get power_save
```

Expect `Power save: off`. Log out, leave the Pi idle, then try repeated SSH
connections from your computer. See the
[Linux wireless documentation](https://wireless.docs.kernel.org/en/latest/en/users/documentation/dynamic-power-save.html).
The runtime setting alone is not a persistent configuration change.

**Only if disabling it improves repeated tests**, save the active profile's
setting. Run on the **Pi**, not WSL:

```bash
WIFI_PROFILE="$(nmcli -g GENERAL.CONNECTION device show wlan0)"
printf 'Active Wi-Fi profile: %s\n' "$WIFI_PROFILE"
nmcli -g 802-11-wireless.powersave connection show "$WIFI_PROFILE"
```

Stop if the profile is empty or `--`. Record the original numeric power-saving
value privately, then:

```bash
sudo nmcli connection modify "$WIFI_PROFILE" 802-11-wireless.powersave 2
nmcli -g 802-11-wireless.powersave connection show "$WIFI_PROFILE"
sudo iw dev wlan0 set power_save off
iw dev wlan0 get power_save
```

NetworkManager value `2` disables power saving for that profile; `iw` applies
the current runtime setting. See the
[profile reference](https://networkmanager.dev/docs/api/1.46.2/settings-802-11-wireless.html).
Do not bring Wi-Fi down or restart NetworkManager during deployment. Test
persistence after a controlled reboot only when recovery access is available.
To undo the saved change, restore the original numeric profile value.

If failures continue, inspect signal strength, access-point isolation, address
conflicts, and logs rather than assuming power saving was the only cause.
Keep actual hostnames, addresses, and Wi-Fi profile names out of public reports.

## Security Limits

HTTPS protects the connection; it does not make the appliance invulnerable.
Use a strong unique web password, keep the OS/dependencies updated, restrict the
LAN/firewall, and keep secrets private. Ensure the legacy root-run shutdown service has been migrated and audit existing
sudo permissions. Permissions such as `777` make application tampering easier;
review them without blindly changing your music library. Limit who can access the
Pi and web UI. Do not expose the service publicly.
