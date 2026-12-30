# Using the web UI

[日本語](webui.md) | English

[Install guide](install_en.md)

Open `http://<IP address>:8080/` in your browser (with the HTTPS configuration, `https://<IP address>/` also works). You can use a phone or a PC.
The web UI does the same things as the [API](api.md) (Japanese). Videos are saved on the server, not on the device you are using.

## The tabs

| Tab      | What you can do                                                                                     |
| -------- | --------------------------------------------------------------------------------------------------- |
| Download | Send a URL, or save it to run later                                                                 |
| Status   | See what is being checked, waiting, running, failed or done. Retry failures and run saved URLs      |
| Sites    | Settings and login for each site                                                                    |
| Alerts   | Notifications for this device and their history (shown only when [notifications can be used](#get-notifications)) |

The web UI follows your browser's language and appears in Japanese or English. Other languages get English. Switch with “JA” and “EN” at the top right of the Download tab; your choice is remembered in that browser. Colors follow the light or dark setting of your device.

## Download a video

1. Paste the video URL. The settings of the site that matches the URL appear below it.
2. Press “Download”. The request is accepted right away, and its progress appears under “Recent”, with the folder, a link to the original page, and a thumbnail when one is available.

### Change the settings for one download

Press “Change” on the settings, edit them, then press “Apply”. They are used only for the next URL you send. The site settings stay the same. To keep the change, check “Also save to … settings” before you press “Apply”. It is then saved to the site settings and used from now on, except for “Login to use”.

### Run it later

“Save for later” only saves the URL. In the Status tab, open “saved for later” to run all of them, or only the first one.

### Retry a failed download

Failed downloads are retried automatically. When one reaches the limit and stops, press “Retry” or “Retry all failed” in the Status tab.
If it says “Login required”, press “Login”. After you log in and save, the download runs again.
You can also swipe a failed row to the right to run it again.

### Download a finished video again

In the Status tab and under “Recent”, swipe a done row to the right. With a mouse, press the round arrow at the right end of the row. It runs when you press “Run again” in the confirmation; “Keep” or going back changes nothing.

- The file is saved under the same name, without a number. A file with the same name is overwritten only after the download succeeds. If it fails, the previous file stays.
- While it overwrites, you need room for both the previous file and the new one.
- If the extension changes (for example, the source changed its format), the previous file stays too.
- If you are asked to close the app that is using the file, stop playing it, then run it again.

### Progress

A running row shows a bar, what is happening (downloading video, downloading audio, downloading, merging video and audio, or finishing), the percentage, the speed and the time left. It updates every 3 seconds.

- When the total size or the video length is unknown, no percentage is shown and the bar keeps moving.
- A short download or merge may finish before the display changes.
- Downloads such as a specified time range only show “Downloading”.

### Remove records

In the Status tab and under “Recent”, swipe a done or failed row to the left to remove its record. With a mouse, press “×” at the right end of the row.

- “Undo” appears right after that. The removal becomes final after 6 seconds, or when you do something else.
- “Remove all done” at the bottom of the Status tab removes every done record after you confirm. This cannot be undone.
- Only the record is removed. Saved videos are kept, and so are partial files left by a failed download.
- If you remove a failure that is waiting to be retried, it is not retried.
- You cannot remove anything that is being checked, waiting or running.

Records are also removed automatically after 30 days ([you can change this](operation.md#設定), Japanese).

## Get notifications

Your device can notify you when a download finishes or fails, even while the web UI is closed.

Notifications require opening the web UI over SSL (`https://`) with a trusted certificate. On an iPhone or iPad (iOS 16.4 or later) you also need to add it to the Home Screen and open it from that icon. Otherwise there is no “Alerts” tab, and the bottom of the Status tab links to the setup page (`/setup.html`, Japanese).

1. Open the “Alerts” tab.
2. Turn on “Notify this device” and allow notifications when your device asks.
3. Turn off “When a download completes”, “When a download fails” or “When a session is about to expire” if you do not need it. This is set per device. The “Login required” notification counts as a failure.

- You get one notification per video. A failure is reported after the automatic retries are used up.
- Requests sent from anywhere are reported to every device that has notifications on. Tapping a notification opens the Status tab. Tapping a login notification opens that site's settings.
- For sites where you saved a login, you get one notice before the session expires: “It has been a while since your last login. Please refresh the session.” The expiry is estimated from the cookie expiry and from how long the previous login lasted. In the Alerts tab you can set, for each site, whether to notify and how many days before (1–7) at what time (default: 3 days before at 09:00). After the notice it is not repeated; the Sites tab just shows “Login again needed” until you log in again.
- Notifications use the language of the web UI. After you switch languages, the next ones use the new language.
- “Notification history” is the same on all devices. It is kept even when notifications are off and is removed after 30 days. It is separate from the records on the Status tab, so removing records does not change it.
- There is no authentication, so anyone who can open the web UI can register for notifications and see the titles.
- The server needs an Internet connection to send notifications.

## Settings for each site

In the Sites tab, set the options, folder and file name for a site. They are used when you send a URL on that domain. URLs that match no site use “Other sites”.

- Every site starts with these defaults. The folder is empty (the top folder). If you clear a box, it goes back to the default.

  | Setting | Default | Meaning |
  | --- | --- | --- |
  | Options | `--format bv*+ba/best --merge-output-format mp4` | Merge the best video and the best audio into mp4 |
  | File name | `%(title)s [%(id)s]` | The title followed by the video ID. For the title only, enter `%(title)s` |

- Settings saved with an older version do not get the mp4 option automatically. Clear the options box and save to use the new default.
- Turning on “Save audio only” removes the default `--format` and `--merge-output-format`, so that the video is not downloaded.
- Press “?” next to a heading to see what the box is for. You can keep it open while you type. Press “?” again or × to close it.
- The help for the options and file name boxes has a table of things you may want. Tap a row to add it and tap again to remove it. Spaces are added for you, and options of the same kind, such as two quality limits, replace each other.
- A download fails if a detail you put in the file name, such as the uploader, is not available for that video. The title and ID always work.
- When the options box is empty, it shows in grey the default and the [options added automatically](download.md#自動で付くオプション) (Japanese). You do not need to type them.
- The values are the same as `options`, `savedir` and `namefield` in the API ([request fields](download.md#リクエストの項目), Japanese).
- Subdomains match too: `example.com` also matches `www.example.com`. If several sites match, the one with the longest domain is used.
- Settings are saved on the server in `settings/sites.json`, so every device sees the same ones.
- **They do not apply when you call the API directly**, for example from iOS Shortcuts.

### Change the steps for a site (module)

The “Module (JSON)” box holds steps that fix the URL or add options before they are passed to yt-dlp. The [format](download.md#モジュールを書く) (Japanese) is the same as in the API.

- Bilibili starts with a standard module. It removes the display language (such as `/ja/`) from the URL and adds `User-Agent:yt-dlp`.
- To go back to the standard module, clear the box or press “Restore the standard module”, then save. While you use the standard one, fixes to it in new versions apply automatically.
- To turn off the standard steps too, enter `{"version": 1, "steps": []}`.
- You can also change it for one download.

### Add or delete a site

- Press “+ Add a site”, enter a name (letters, digits, `-` and `_`, up to 64) and its domains, then save.
- You can remove a site you added with “Delete this site”. Its saved cookies are removed too. The built-in sites cannot be deleted.

## Sites that need a login

yt-dlp cannot log in to some sites with a user name and password.
Instead, this server saves the **cookies** (data that shows you are logged in) from a browser login for each site, and uses them to download. You do not need to export a cookies.txt file.

Once saved, they are used automatically when you send a URL on that site. Videos that need no login still work when the cookies are missing or expired.

These sites are built in. You can use other sites by [adding them](#add-or-delete-a-site).

| Site        | Name in the API | Domains                           |
| ----------- | --------------- | --------------------------------- |
| YouTube     | `youtube`       | youtube.com, youtu.be, google.com |
| Niconico    | `niconico`      | nicovideo.jp, nico.ms             |
| Instagram   | `instagram`     | instagram.com                     |
| X (Twitter) | `x`             | x.com, twitter.com                |
| Bilibili    | `bilibili`      | bilibili.com, b23.tv              |

> Use a separate account from your everyday one. Some sites lock or restrict an account when its cookies are used from another environment.

### Log in and save

1. In the Sites tab, choose a site and press “Log in”. A browser on the server opens, sized to fit your screen.
   - For a site you added, you are asked for the URL of its login page the first time.
   - When a URL you sent needs a login, you can also start from the message that appears.
2. Log in on the page shown. You can also complete CAPTCHAs and two-step verification there.
   - Tap an input field to bring up your device's keyboard.
   - To use a password manager, see [Paste your ID and password](#paste-your-id-and-password).
   - The top right shows the site name, the time left, and the host name of the current page.
3. When you are logged in, press “Save”.

Only one login can run at a time. It ends automatically after 900 seconds (change this with `SESSION_TIMEOUT`).

### Buttons at the bottom

| Button           | What it does                                                                                              |
| ---------------- | --------------------------------------------------------------------------------------------------------- |
| Stop             | Ends without saving anything                                                                              |
| Back             | Goes to the site's previous page                                                                          |
| Reload the page  | Reloads the site's page                                                                                   |
| Keyboard         | Shows or hides your device's keyboard                                                                     |
| Paste            | Opens a card for your ID and password                                                                     |
| Hide the buttons | Lets you reach the part of the site behind the buttons. A small button at the bottom right brings them back |
| Save             | Saves the cookies and ends                                                                                |

### Paste your ID and password

1. Press “Paste” and enter your ID and password in the card. Autofill from a password manager works too.
   When both are filled in by pasting or autofill, you move on automatically. If you typed them, or entered only one, press “Done, send to the site”.
2. Tap the ID field on the site, then press “Send ID”. It turns into a green “✓ ID sent”.
3. Tap the password field on the site, then press “Send password”. The card closes when both are sent.

- The web UI cannot tell which field is for the ID, so the value goes into the field you selected. If it went into the wrong one, press “Undo” (you cannot undo after tapping elsewhere on the site).
- Spaces and line breaks around the values are removed. To send them again, press “Paste” again.
- The values stay only in this page, and are erased when the login ends.

### Saved cookies

- Cookies are saved on the server as `cookies/<name in the API>.txt`. **Treat them like passwords**: do not share them or commit them to Git.
- Only cookies of that site are saved. For a site you added, that means the domain of the URL you entered at the first login (such as `example.com`); editing “Domains” does not change it. To change the URL, delete the site and add it again.
- Saving again overwrites them. After you save, stop, or run out of time, the browser on the server and its history are discarded.
- The web UI has no authentication. Use it only inside your LAN. When you use it from outside, always restrict who can connect with Cloudflare Access ([Access from outside](cloudflare.md), Japanese).

## Swipe between tabs

On a phone, swipe left to go to the next tab and right to go to the previous one. The order is Download, Status, Sites, Alerts (when it is shown).

- On a done or failed row, swiping left removes its record and swiping right runs it again (except rows that need a login). To go from Status to Sites, swipe on the heading or an empty area, or press the tab at the bottom.
- Swiping does not switch tabs while a panel or a site's settings is open, or on a wide screen where the tabs are listed on the left.

## Go back or cancel

- Swipe down on a panel that opened from the bottom to discard the changes and close it.
- Swipe right on a site's settings to return to the list. If you had unsaved changes, press “Back to editing” to continue.
- The back button of your device or browser does the same.

## Use it as an app

Add the web UI to your device to open it from its own icon, without the address bar.

| Device                  | How to add it                                                                 | Requirement                                |
| ----------------------- | ----------------------------------------------------------------------------- | ------------------------------------------ |
| iPhone, iPad            | In Safari, choose “Add to Home Screen” from the share button                  | None                                       |
| Chrome on Android or PC | Choose “Add to Home screen” or “Install” from the menu (names vary by version) | Opened over HTTPS with a trusted certificate |

- On Android and PC you cannot install it from `http://` on your LAN, or from `https://` with the self-signed certificate. Use your [Cloudflare Tunnel](cloudflare.md) URL (Japanese).
- It does not work offline or when the server cannot be reached.
- If it says “Your session has expired”, press “Reload” and log in again.
- If you had already added it to an iPhone home screen, remove it and add it again to get the new icon.
- If you stay in Safari on an iPhone, a right swipe from the left edge also triggers Safari's own back gesture, so the page may appear to move twice or go back to the page you viewed before. This does not happen when you open it from the home screen.
