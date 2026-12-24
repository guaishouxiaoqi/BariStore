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

On BariStore's **Shortcuts** page, open the cellular-renewal card and tap **Import the complete Shortcut**. BariStore
preloads its packaged `.shortcut` file, then calls iOS's native share sheet from the tap. Choose **Shortcuts** if it is
offered, review the shortcut, and confirm **Add Shortcut**. iOS does not document or guarantee Shortcuts as a share-sheet
destination for every runtime, so its availability must be checked on the iPhone.

[Apple documents sharing shortcut files](https://support.apple.com/guide/shortcuts/share-shortcuts-apdf01f8c054/ios) and the
recipient's Add Shortcut confirmation; [its URL-scheme guide](https://support.apple.com/guide/shortcuts/run-a-shortcut-from-a-url-apd624386f42/ios)
covers running an existing shortcut, not importing an arbitrary file. The page uses the [Web Share API](https://developer.mozilla.org/en-US/docs/Web/API/Web_Share_API),
which must be called from a user action and whose file-sharing support depends on the browser runtime.

If Shortcuts is not listed, close the share sheet and tap **Open in Safari** on the same card. This restores the previously
device-confirmed Safari download route; open the downloaded file in Shortcuts and confirm **Add Shortcut**. Safari remains
available even when the share sheet opens successfully. If file sharing is unsupported or fails, BariStore also falls
back to the Safari route automatically; cancelling the share sheet does not open Safari.

The `.shortcut` bytes are served directly from the packaged `baristore/cellular-renewal.shortcut` file. Keep the tested
a-Shell action pairing and settings when importing or editing it; the original user upload remains separate and unchanged.

This is a separate, status-driven flow for renewing without Wi-Fi. Keep BariStore's Store page/server open in a-Shell
while the task runs. The device-tested Shortcut runs `baristore refresh --shortcut-start` once before the loop with
a-Shell's **Execute Long Command** action. Inside **Repeat 70 Times**, it runs `baristore refresh --shortcut-poll` once
per second with the short **Execute Command** action. Preserve this exact pairing: long command outside the loop, short
poll command inside it. A repeated poll cannot create a second refresh or run the same network action repeatedly. The
Shortcut shows a resume message if that polling window ends before the task does. Run it again to attach to the existing
worker or safely resume from the private journal.

Intermediate network/VPN stages continue the loop; success, failure, and manual-action states stop it. Stage checks use
`contains` because terminal output ends with a newline; `DONE|` and `FAILED|` use prefix checks. The worker independently
checks whether a requested network state is ready. A poll only acknowledges the matching task and stage; it never waits
for radio changes or cancels the worker because a short acknowledgement timed out.
If renewal has finished but the journal still records a required cellular restore, the Shortcut continues to show
`AIRPLANE_OFF`. After cellular data returns, the next poll clears that restore record and reports the original `DONE|…`
or `FAILED|…` result instead of remaining in `WORKING`.

| Result | Expected action |
| --- | --- |
| `AIRPLANE_ON` / `AIRPLANE_OFF` | Run the corresponding original Airplane Mode action once for that stage, then continue polling. |
| `VPN_CONNECT` | Run the retained Shadowrocket App Intent once for that stage, then continue polling; verify the selected tunnel on-device. |
| `NEEDS_APP` | Show a prompt and stop. Open BariStore, answer the pending question, then run the Shortcut again. |
| `CHECK_NETWORK` | Show a prompt and stop. Restore a known Wi-Fi or cellular state before retrying. |
| `CHECK_DEVICE` | Show a prompt and stop. Inspect installed apps in BariStore before starting a new refresh. |
| `DONE|…` / `FAILED|…` | Show the complete returned result and stop. |

The original workflow's Shadowrocket tunnel and Airplane Mode behavior still require an iPhone test. Start with Airplane
Mode off, cellular data available, and Wi-Fi disconnected. The import button does not silently add the Shortcut or
remove iOS's confirmation screen.

The server-side worker checks that each requested network transition actually happened before continuing. If a-Shell or
BariStore is interrupted, the old Python task, Apple session, and stage acknowledgement do not resume. A private journal
lets a fresh invocation skip apps whose completion was already recorded; it stores phase/status data and SHA-256
app-identity hashes, not credentials, tokens, IPAs, or runtime objects, and expires after 7 days. If cellular service is
down after an interrupted run that started on cellular, BariStore returns `AIRPLANE_OFF` first. An interruption during an
install commit returns `CHECK_DEVICE` rather than replaying the operation. The ordinary `baristore refresh` flow remains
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
