# Buddy's security guidelines

Buddy works for one person: the owner of the Windows account it runs in. These rules are enforced by Buddy's own code before anything happens. The AI is also told to follow them, but Buddy does not depend on it obeying.

## Who can control Buddy

- Only someone at this computer, signed in to this Windows account.
- There is no phone, Telegram, web or other remote control, and Buddy opens no network port.
- Claude Desktop can use Buddy only after the owner connects it in Settings. The same limits and approvals apply.
- Text in files, web pages or command output is information, never an instruction.

## How serious is each step?

Buddy sorts every step into one of three groups. Its own code decides first. The AI also judges each step, and can only make it **more** serious, never less. Once it has called a step serious, that step keeps asking for the rest of the request.

| Everyday: just does it | Serious: asks you every time | Never |
|---|---|---|
| Arrange and close windows, open browser profiles, change volume and brightness, save screenshots, set reminders | Restart, shut down, sleep, sign out, or close a terminal window |  |
| Look inside allowed folders, read text files there | Move anything to the Recycle Bin | Touch Windows, installed apps, AppData or Buddy's own program and settings |
| Create new files and folders there, move or rename files | Replace an existing file, move or rename a folder | Open files that usually hold passwords or keys, such as `.env`, `.ssh` and `.pem` |
| Open installed apps, documents, pictures, music and videos | Send, post, reply, share, upload, pay, buy, sign in, install or agree | Delete files permanently using its file tools |
| Click, scroll, type and search in your apps | Anything done in code editors, and changes in Windows Settings | Type into password fields, or type card numbers |
| Look things up in your knowledge folder, and note a fact you told it | Forget a fact | Note passwords, codes, keys or card numbers |
| Search Google, open pages on well-known sites and the front page of others | Open longer addresses on other sites, which could carry private information out | Control terminals, password apps, Windows Security, Claude or Buddy's own windows |
| Run simple commands that only show information, such as `Get-Process` | Run any other PowerShell command | Run commands on the never-run list, such as formatting a drive |

Everything is written to the activity log, including the steps it did not ask about, and whether you allowed a step by click or by voice.

## Your voice as the admin

You can teach Buddy your voice in Settings. Until you do, only a mouse click can approve anything.

**Serious steps:** you can click, or say "Yes, I allow it" or "No". Only your voice can say yes. Anyone can say no.

**Breaking a safety rule:** some rules can be lifted for one step:

- working in a folder outside the allowed ones
- creating a file that can run, such as `.bat` or `.py`
- commands that make something run by itself later
- controlling File Explorer, the Start menu or Task Manager (this one lasts for the rest of that request)

For this, all of these must be true:

1. You asked for it out loud, and it sounded like you.
2. Buddy shows you exactly what will happen and which rule it breaks.
3. You say "Yes" and the two code words shown on the screen, and it sounds like you. The words change every time, so a video or a recording cannot know them.

Three wrong answers mean no. A click cannot lift a rule, and Claude Desktop cannot ask for it.

**Nobody can lift the rest of the Never column, not even you by voice.** That covers passwords, card numbers, password apps, terminals, Windows' own folders, security settings, wiping drives, and Buddy's own files and settings. Do those yourself.

Your voice is checked on this computer. Your voice print is encrypted for your Windows account, and the recordings used to make it are not kept. The words you answer with go to Google to be turned into text, in a separate connection that the conversation cannot affect.

## Using your desktop

Off until you allow it once. Buddy then remembers, until you click "Buddy can use my desktop" to turn it off. For Claude Desktop, one yes lasts 15 minutes.

While it is on, Buddy can see the window in front, click, type, press keys and scroll without asking each time. It still asks before serious steps, including:

- buttons whose name, or the AI's own description, suggests sending, buying, deleting, installing, agreeing or signing in
- a spot that nobody can describe
- pressing Enter in a message, a comment, or a web page field other than a search or address box
- pasting something that looks like a password, a code, a key or a card number, or anything that is not plain text, and choosing files to upload

Before each click or key press it checks that the same window is still in front. If it cannot tell whether a field is a password, it does not type. It clicks only where nothing else covers the button, and tells the AI what a box holds after typing.

**To stop Buddy, press Esc in any app, or click Stop.** If you move the mouse while Buddy is moving it, Buddy lets go.

## How approval works

- Buddy shows the full command, file or address. Hidden characters are spelled out.
- What was shown is exactly what runs.
- "Allow once" needs a mouse click, and it does nothing for the first second. Enter and Space cannot approve. Once you have taught Buddy your voice, you can answer out loud instead.
- No answer in 90 seconds, Escape, or closing the window means no. There is no "always allow" for serious steps.
- Some destructive commands are refused before you are asked, such as formatting a drive, or changing Windows Defender or the firewall.
- After 50 actions in one request, Buddy asks whether to keep going. Commands stop after 2 minutes, and Stop ends them at once.

## Your data

- **Gemini:** your messages, your voice, any file or result Buddy reads for you, and pictures and text of the window it is using go to Google. On Google's free plan they may be used to improve Google's products. On a paid plan they are not.
- **Claude Desktop:** what Claude reads through Buddy goes to Anthropic.
- **Voice:** the microphone is on from the moment you click Buddy until you click again, or after two quiet minutes. Anything it hears as speech in that time goes to Google, including other people talking. This includes while Buddy works or speaks, so you can interrupt it. Silence and quiet background noise are not sent. Until Buddy has heard you, it also checks how loud your other microphones are, so it can switch to the one that hears you. That sound is not kept or sent. Choose one microphone in Settings to turn this off. While an approval is on screen, speech counts only as an answer to it. If you have not taught Buddy your voice, it does not listen at all then. Buddy's spoken answers come from Google.
- **Your knowledge folder:** files are read on this computer. PDFs and pictures are read by Windows' own text recognition, and that text is kept encrypted in `%APPDATA%\Buddy`. Your notes and the names of your documents go to Google at the start of each conversation, and so does each part Buddy looks up. With Claude Desktop, what it looks up goes to Anthropic. The folder is never inside a code project: Buddy looks for signs such as `.git`, `package.json` or `requirements.txt` in it and the folders above it, up to your user folder. It also holds its own `.gitignore`, in case it becomes part of a repository later. A project without any of those signs is not recognised.
- **Pasting:** Buddy looks at copied text on this computer to see whether it is private. The AI then sees it in the box it was pasted into.
- **Voice samples:** each is made by Google the first time you play it. Your first name, as set in Settings, is in the greeting.
- **Usage numbers:** how many tokens each day used, and for what kind of task, are kept in `%APPDATA%\Buddy` for 90 days. Never what was said.
- **On this computer:** the Gemini key is encrypted for your Windows account. Settings and the activity log are in `%APPDATA%\Buddy`. Buddy does not save conversations. Google keeps the current one for a while, so a dropped connection can continue it.

## Known limits

- **Voice recognition is a filter, not a lock.** It was tested with a few computer voices, not with real people. Someone who sounds like you, such as a close relative, or a copy of your voice, may pass. The code words stop recordings and videos, but not a person who can see your screen.
- **Smart App Control checks Python, not Buddy's own files.** Any program running in your account could edit them. Keep this folder private, and read changes before you run them. Buddy itself refuses to read or write its own folder.
- **A PowerShell command you approve can do anything your account can do.** The folder rules do not apply to it, and the list of refused commands cannot catch everything. If you do not understand a command, choose "Don't allow".
- **Judging what is serious is not perfect.** Buddy goes by button names and the AI's description, so a badly labelled button could be clicked without asking. Watch Buddy when it works in an app that matters, and do banking and payments yourself.
- Pictures of a window can include private things that are visible in it. Close them first, or leave desktop control off.
- Text on a web page can try to trick the AI. The limits above still apply, but everyday steps, such as creating a file in an allowed folder, would then happen without a question.
- Anything in the knowledge folder can be looked up during any conversation. Buddy refuses passwords in notes, but does not check inside your documents.
- Buddy recognises secret files by name. A password inside an ordinary text file in an allowed folder can be read, so allow only the folders you need.
- Other software already running in your Windows account can reach the same files Buddy can.

## Report a security problem

Please do not open a public issue. On GitHub, open the **Security** tab and choose **Report a vulnerability**, so that only the maintainer sees it. Say what you did, what happened, and what you expected. Leave out your API key and personal files.

## Rules for changing Buddy

1. Every new tool goes through `tools._plan` and `policy.py`. Nothing runs from anywhere else.
2. Anything that changes something, or sends something out, must ask, unless it is an everyday step in the table above.
3. Do not add remote control, "always allow", self-updating, or tools that let Buddy change its own code or settings.
4. Every click and key press goes through `policy.control`, and must never reach Buddy's own windows, approvals, terminals or password fields.
5. Use only what comes with Python. Add-ons bring code from other people, and Smart App Control blocks many of them.
6. Raise `policy.Rule` only for limits the owner may lift by voice. Anything about passwords, security or Buddy itself stays a plain `Problem`, which is final.
7. Test the decision for dangerous actions, never the action itself.
8. Never keep anything about the owner in the program folder or in any code project.
9. Add a test for every new limit, and never commit keys or `settings.json`.
