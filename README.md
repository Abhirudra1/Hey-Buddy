# Buddy

A personal voice assistant for Windows, by Abhinav Singh. Click Buddy and talk, and it does the task: opens apps and websites, clicks and types in them, finds and organises files, and runs commands. It asks you before anything serious.

![Buddy's home screen](docs/home.png)

- **Live conversation** with Google Gemini, in English, Hindi or a mix. Talk over it at any time.
- **Works in your apps:** it sees the window in front, clicks, types, scrolls and reads whole pages.
- **Knows you:** give it your own documents and facts. They stay on your computer until you ask about them.
- **Clear limits:** sending, paying, deleting and installing always need your yes. See [SECURITY.md](SECURITY.md).
- **Plain Python:** only what comes with Python, no packages to install. It can also give Claude Desktop its tools.

| It does the task | It asks before serious steps |
|---|---|
| ![A chat with Buddy](docs/chat.png) | ![Buddy asking for permission](docs/card.png) |
| **Your documents and facts** | **What it uses** |
| ![The Knowledge page](docs/know.png) | ![The Usage page](docs/usage.png) |

The names, files and numbers in these pictures are made up.

## Download and run

You need Windows 11 and a free Gemini API key.

1. Install Python 3.15 or newer. Buddy is used every day with the 32-bit version, so that is the safest choice. In a terminal:

   ```powershell
   winget install --id Python.Python.3.15 --exact --architecture x86
   ```

   Or use the [Python website](https://www.python.org/downloads/windows/), and leave "tcl/tk" ticked.
2. Download `Buddy.zip` from [the latest release](../../releases/latest), and extract it to a folder you will keep, such as `Documents\Buddy`.
3. Double-click `Buddy.pyw`. If Windows asks which app to use, choose Python. If nothing opens, run `py Buddy.pyw` in that folder to see why.
4. For an icon on your Desktop, choose **General > Add icon** in Buddy.

There is no `.exe`: Buddy is plain code you can read before you run it. To update, download the new release and replace the folder. Your settings are kept elsewhere, in `%APPDATA%\Buddy`.

## Run it from the code

Click the green **Code** button on this page and copy the address. Then:

```powershell
git clone <the address> Buddy
cd Buddy
py Buddy.pyw
```

| Command | What it does |
|---|---|
| `py Buddy.pyw` | Opens Buddy |
| `py Buddy.pyw check` | Checks Gemini, the microphone and desktop access. Uses a few Gemini tokens |
| `py -m unittest` | Runs the tests. No key or microphone needed |

Keep the code outside `AppData` and the temporary folder, or some tests will fail.

## Set up

1. Open **Connections** and add a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey), or connect Claude Desktop there and restart Claude Desktop.
2. Check the folders Buddy may use, in **Permissions**.
3. Click **Check now** in **General** to see what is working.

If you move Buddy's folder, make a new shortcut. Buddy repairs the Claude Desktop connection when it next opens.

## Use it

Click Buddy's face and talk. It answers within about a second and keeps listening until you click to stop. Talk over it at any time: it goes quiet, stops what it is doing and listens to you first. The first time a task needs your apps, Buddy asks to use your desktop, and remembers your answer. After that it asks only before serious steps, such as sending, paying or deleting.

Minimise the window and Buddy floats on your desktop. Drag it anywhere, click it to talk, double-click it to open the window, or right-click it for more. While it works, click its red button to stop it.

Buddy follows your Windows light or dark theme the next time it opens.

Press **Esc** at any time to stop it. **Ctrl+Alt+B** starts or stops listening from any app.

Some things to say:

- "Minimise this", "Put Chrome on the left and Word on the right", "Show the desktop"
- "Open YouTube in my Work profile"
- "Set the volume to 40", "Next song", "Open Bluetooth settings", "Take a screenshot"
- "Remind me in 20 minutes to drink water"
- "Show me how to add a filter here": Buddy points at the right places on the screen

**Its voice:** on the **Voice** page, press play next to a voice to hear it, and click the one you like.

**Typing:** Ctrl+Z takes back what you typed, and Ctrl+Y brings it back.

**In the browser**, Buddy checks that its click lands on the right thing and that a box really holds what it typed. It can paste what you copied, and read a whole page, also the part below the screen: "Read this page and tell me the main points".

## What Buddy knows about you

Open **Knowledge** in the menu on the left. Add short facts and your own documents: PDF, Word, Excel, PowerPoint, text, or photos of text. You can also say "Remember that my sister lives in Pune". Then ask: "When does my lease end?"

It is all kept in one folder, `Documents\Buddy Knowledge` unless you choose another place. If that place already holds other files, Buddy makes its own folder inside it. When you change the place, your documents and facts move along. Buddy refuses a folder that belongs to a code project, so your documents are not published with the code. Nothing you add to Knowledge is in Buddy's code.

## How much it uses

The **Usage** page shows the Gemini tokens Buddy used today, in this chat and each day, what they were for, and what they would cost at most on the paid plan. The menu shows today's number. To use fewer, start a new chat for a new subject, or set how much of a chat Buddy keeps in mind to Short.

## Answer by voice

To answer Buddy's questions out loud, open **Voice**, click **Teach Buddy my voice** and read six sentences.

## Safety

Read [SECURITY.md](SECURITY.md) for what Buddy can and cannot do, and where your data goes.

## Code

| File | What it does |
|---|---|
| `app/policy.py` | The limits checked before every action |
| `app/tools.py` | Everything Buddy can do, and the approval step |
| `app/live.py`, `app/rules.txt` | The live conversation with Gemini, and the instructions it gets |
| `app/websocket.py` | The encrypted connection it uses |
| `app/desktop.py` | Seeing the screen, mouse and keyboard |
| `app/knowledge.py` | The owner's documents and notes: reading, searching, remembering |
| `app/usage.py` | Counting tokens |
| `app/claude.py` | Claude Desktop connection |
| `app/ui.py` | The window |
| `app/voice.py`, `app/voices.json` | Recognising the owner's voice, and sample voices to compare with |
| `app/audio.py`, `app/echo.py` | Microphone, speaker, sounds and echo removal |
| `app/win.py`, `app/config.py` | Windows features, settings and log |
| `app/check.py` | The "Check now" self-test |

## Contribute

Ideas, bug reports and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first. Report security problems privately, as described in [SECURITY.md](SECURITY.md#report-a-security-problem).

## Licence

[MIT](LICENSE), copyright 2026 Abhinav Singh. You may use, change and share Buddy, as long as you keep that notice.
