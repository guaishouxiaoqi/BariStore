# BariStore Shortcuts (a-Shell, a-Shell mini)

Made once in the **Shortcuts** app with a-Shell's **Execute Command** and **Execute Long Command** actions.
BariStore shows the commands in Options › Shortcuts, ready to copy.

- [BariStore on the Home Screen](#baristore-on-the-home-screen): one tap opens the store.
- [Add to the Home Screen with a profile](#add-to-the-home-screen-with-a-profile): the same, or JIT, with no Shortcut.
- [Refresh all](#refresh-all): renews every app, in the background too.
- [Refresh all over cellular](#refresh-all-over-cellular): a status-driven Shortcut changes Airplane Mode as needed.
- [Refresh by itself](#refresh-by-itself): an automation runs Refresh all for you.
- [Open an app with JIT](#open-an-app-with-jit): one tap starts an app with JIT.

Execute Command's **Show More** has **Open the app to execute the commands?**: **Yes** opens a-Shell. **Execute Long
Command** (iOS 27) runs the command in the background for as long as it takes, BariStore telling it how far it got,
and gives its output to the Shortcut. Execute Command with **No** gives up after 10 seconds ("The operation took too
long").

The first step connects your loopback VPN with iOS's own **Set VPN**: **Connect**, and the VPN as Settings › VPN
names it (**Clash Mi**, or LocalDevVPN). BariStore waits a few seconds for it to connect.

## BariStore on the Home Screen

1. **Connect the loopback VPN** (Set VPN: Connect, Clash Mi). Optional: then it needs no tap.
2. **Execute Command** (a-Shell): `baristore`, Open the app: **Yes**.

Name it **BariStore**, then ⓘ › **Add to Home Screen**. While BariStore runs, it shows the running store.

<img src="icon.png" width="60" alt="BariStore's icon"> Its icon: touch and hold it, **Save to Photos**, then choose it
in **Add to Home Screen**.

## Add to the Home Screen with a profile

Options › Shortcuts › **BariStore on the Home Screen** or **Open an app with JIT** › **Add to Home Screen** (and the
last screen of setup, for BariStore): BariStore makes a configuration profile with a Web Clip, whose address is
the URL scheme of the app it runs in (`ashellplus://baristore` in a-Shell; for JIT a link,
`ashellplus://baristore%20open%20jit%20APP`, or `lcjit` for an app in LiveContainer; `ashellmini` in a-Shell mini:
both apps take `ashell`, and iOS may open the other one), and hands it to Safari. Then **Settings › Profile
Downloaded › Install**: the icon appears on the Home Screen. The Web Clip is full screen, as LiveContainer's: a tap
opens BariStore without Safari and without a question (a Web Clip in Safari asks to open a-Shell at every tap), and
an empty card of it may stay in the App Switcher. BariStore starts JIT at once (no question: the tap is the ask). If the loopback VPN is not connected, BariStore waits for it: connect it (Clash Mi), come back,
and the app opens; on mobile data it asks for Airplane Mode on and off as any JIT task does. Cancel ends the wait.
Refresh all and Refresh by itself stay Shortcuts. To remove it, delete
the icon, or the profile in Settings › General › VPN & Device Management. Adding the same icon again replaces it.
Untested on device.

## Refresh all

Free Apple ID apps last 7 days from signing. This renews them all in one tap and keeps their data.

1. **Connect the loopback VPN** (Set VPN: Connect, Clash Mi)
2. **Execute Long Command** (a-Shell): `baristore refresh`
3. **Show Notification**: the result of Execute Long Command.

It answers in one line, in BariStore's language: "3 apps refreshed, valid for 6 days.", with "Not refreshed: X (why)."
for an app it could not renew, or why not at all ("Couldn't refresh the apps. Not on Wi-Fi. Join Wi-Fi and try
again."). Apps signed with a certificate need no refresh and are counted apart.

- Refresh needs Wi-Fi with the loopback VPN connected, as installing does. Off Wi-Fi it says so at once.
- It takes seconds: only the profiles are renewed. An app signed with another certificate is signed and installed
  again, keeping its data, which takes longer.
- When Apple asks something only you can answer (a certificate to revoke, an App ID to reuse), the refresh stops
  and says so. Open BariStore and tap **Refresh all** in My Apps.

## Refresh all over cellular

On BariStore's **Shortcuts** page, use **Import the complete Shortcut** on the cellular-renewal card. BariStore sends the
packaged `.shortcut` file to Safari from a temporary local address and keeps a-Shell alive while iOS requests it. Open
the file iOS presents and tap **Add Shortcut**; iOS still requires the user's confirmation. The button imports a real
Shortcut file, not a set of manual setup steps.

The packaged file is the owner's exported Shortcut, copied unchanged (SHA-256
`727ea8b75b0d4ada87a82470c6e9845d1e660fa4f24a8162b2cd23eacf043085`). Its existing 31 actions and **Repeat 70 Times**
block are retained, including its two Shadowrocket App Intents and Airplane Mode actions. The file has no readable VPN
profile name: its App Intent parameters do not identify which tunnel Shadowrocket will start. Confirm the chosen tunnel
on the iPhone before using the renewal flow; BariStore does not replace or rewrite those intents.

This is a separate, status-driven flow for renewing without Wi-Fi. Keep BariStore's Store page/server open in a-Shell
while the task runs. The Shortcut repeatedly invokes `baristore refresh --shortcut` and acts on the returned stages:

| Result | Expected action |
| --- | --- |
| `AIRPLANE_ON` / `AIRPLANE_OFF` | The exported Shortcut toggles Airplane Mode as directed. |
| `VPN_CONNECT` | The exported Shadowrocket App Intent runs; verify the selected tunnel on-device. |
| `NEEDS_APP` | Answer the question in BariStore, then run the Shortcut again. |
| `DONE|…` / `FAILED|…` | Terminal result. |
| `CHECK_NETWORK` / `CHECK_DEVICE` | **No explicit branch exists in this exported file.** Stop the Shortcut. For `CHECK_NETWORK`, restore a known network state before retrying. For `CHECK_DEVICE`, inspect installed apps in BariStore and deliberately restart with ordinary **Refresh all**. |

The missing `CHECK_*` branches mean this unmodified export is not yet verified for every interruption/recovery path. The
normal flow also needs an iPhone check that the Shadowrocket intent selects the intended tunnel and that iOS accepts the
Airplane Mode actions. Start with Airplane Mode off, cellular data available, and Wi-Fi disconnected. The import button
does not silently add the Shortcut or remove iOS's confirmation screen.

The task checks that a requested network transition actually happened before it resumes. If a-Shell/BariStore is
interrupted, the old Python task, Apple session, and stage acknowledgement do not resume. A private journal lets a fresh
invocation skip apps whose completion was already recorded; it stores phase/status data and SHA-256 app-identity hashes,
not credentials, tokens, IPAs, or runtime objects, and expires after 7 days. If cellular service is down after an
interrupted run that started on cellular, BariStore returns `AIRPLANE_OFF` first. An interruption during an install
commit returns `CHECK_DEVICE` rather than replaying the operation. The ordinary `baristore refresh` flow remains
unchanged and still needs Wi-Fi with the loopback VPN; persistence does not make iOS run BariStore fully unattended.

### Optional progress and Wi-Fi wait

`baristore refresh --progress --wait-wifi=60` waits up to 60 seconds for Wi-Fi before starting.
The wait accepts 0 to 300 seconds. It never changes network settings. The command emits
`STATUS: STARTED`, `STATUS: NO_WIFI`, `STATUS: WAITING_FOR_NETWORK`, `STATUS: RETRYING`,
`STATUS: STEP …` and a final `STATUS: COMPLETED` or `STATUS: FAILED` as applicable.
Shortcuts may deliver command output only after execution. The wait runs inside BariStore.
Without either option the command still returns its usual summary.

## Refresh by itself

Make the Refresh all Shortcut first. Then **Shortcuts › Automation › New Automation**:

1. **When**: Time of Day, Daily (or When Charger Is Connected). Choose **Run Immediately**.
2. **Run Shortcut**: Refresh all.

Once a day keeps 7-day apps going. Off Wi-Fi it does not refresh: Refresh all's notification says so.

## Open an app with JIT

1. **Connect the loopback VPN** (Set VPN: Connect, Clash Mi)
2. **Execute Command** (a-Shell): `baristore openjit` and the app's identifier, Open the app: **Yes**. For example
   `baristore openjit com.kdt.livecontainer.ABCDE12345`; Options › Shortcuts › Open with JIT gives it for
   each app. An app inside LiveContainer: `baristore openjit lc` and its identifier, as My Apps › In
   LiveContainer shows it (`baristore openjit lc com.example.app`): LiveContainer opens it with JIT at once.

Name it after the app, then ⓘ › **Add to Home Screen**.

- JIT needs the loopback VPN connected, on Wi-Fi or in Airplane Mode (as StikDebug); not on mobile data alone.
- The app starts with JIT at once. On a device with TXM (iOS 26 on newer devices, every device from iOS 27) the app
  asks a-Shell for its JIT memory as it runs: leave a-Shell in the background (silent audio keeps it running) until
  you are done with the app.
- The JIT script (universal, legacy, geode, macios or detach, as in StikDebug, or one imported in Options › JIT
  scripts: `js:` and its name) is chosen on the app's page, or given after the identifier:
  `baristore openjit APP universal`.
