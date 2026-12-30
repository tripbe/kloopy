# Building the firmware on Windows

You only need this to build firmware with your own options, or firmware that isn't in a release yet. To **flash** Kloopy's
ready-made firmware, the installed app is enough: choose it on the Firmware page, or open a `.uf2` file there.

Kloopy builds in a container, a closed Linux environment that brings the compiler and QMK's tools along. You
install Docker Desktop, but no QMK and no ARM compiler. Kloopy's releases are built in the same container.

Tried on Windows 11 on 2026-12-30 with Docker Desktop 4.103.0, WSL 3.0.5 and Python 3.12, for the Adept with
all features. The times are from that PC and its internet connection.

## What you need

- Windows 11, and administrator rights for the installation
- About 11 GB of disk space: Docker Desktop 4 GB, its data with the build container 5 GB, the QMK source 1.3 GB,
  Python packages 0.2 GB
- [Git](https://git-scm.com/download/win) and [Python 3.12 or newer](https://www.python.org/downloads/)

The installed Kloopy app can't build in a container. It takes Kloopy's source, as described below. Both can be
on the same computer, but quit one before you start the other.

Don't want to install Docker? GitHub can build for you, but only in **your own fork** of Kloopy: see
[Without Docker](#without-docker-build-on-github).

## 1. Install WSL and Docker Desktop

1. Open PowerShell and run these two lines. Windows asks for permission each time.

   ```powershell
   wsl --install --no-distribution
   winget install --id Docker.DockerDesktop -e
   ```

2. **Restart Windows**, with "Restart" and not "Shut down".
3. Start Docker Desktop, read its terms, and wait until it shows "Engine running".

## 2. Get Kloopy's source

In PowerShell, in the folder where you want it:

```powershell
git clone https://github.com/tripbe/kloopy.git
cd kloopy
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r kloopy\requirements.txt
```

To test a version that isn't released yet, add its branch: `git clone -b <branch> https://…`.

Use a normal clone, not a git worktree. On Windows the container can't build from a worktree; Kloopy says so.

## 3. Build

1. Start Docker Desktop, then Kloopy:

   ```powershell
   .venv\Scripts\python.exe kloopy\bin\kloopy
   ```

2. Switch to **Expert** at the top right and open the page **Firmware**.
3. Click **Build New…** and choose **Build your own, or Ploopy's original firmware**.
4. At **Build with**, choose **QMK container (Docker / Podman)**. If it can't be chosen, **Set Up Building…**
   shows what is missing.
5. Choose the options. "All features" in the ready-made firmware is **Gestures per layer** and **More settings
   memory** switched on, the rest as it is.
6. Click **Next** and read what would change. To build without flashing, untick **Flash it after
   building**; the button then says **Build**.

| | First build | Later builds |
|---|---|---|
| Download the build container | 1½ minutes | |
| Download the QMK source | 7½ minutes | |
| Compile | 3 minutes | 3 minutes |
| **Together** | **12 minutes** | **3 minutes** |

While the QMK source is downloaded, nothing new may appear for several minutes. That is normal. **Cancel** stops
the build and its container.

Kloopy checks the finished file and keeps it in the firmware library: **Something kept on this computer: a
build, file or backup**.

## 4. Flash

Flashing replaces the firmware on the trackball. Kloopy backs up its buttons, macros and settings first.

1. Plug in only one trackball of that model.
2. On the page **Firmware**, click **Flash…**, choose your build and follow the steps. When Kloopy asks for
   it, hold any button of the trackball for 2 seconds within the next 10. Missed it? Click **Ask the Trackball Again**.
3. Wait until Kloopy says that the trackball is back. If it isn't found, unplug it, plug it in again and click
   **Find trackballs**.

Don't start flashing mode by holding a button while plugging the trackball in, unless Kloopy asks you to: that
also resets its settings.

## 5. Test

- The page **Trackball Info** shows which firmware is running.
- Check your buttons, a gesture, the wheels and a macro.
- Try what you built it for.

Something wrong? Flash an earlier build from the library, or the ready-made firmware. If you report a problem,
add the text from **Show Details** in the build window, without your user name and serial numbers.

## Without Docker: build on GitHub

This also works in the installed app. **You need your own copy of Kloopy on GitHub, a fork.** In tripbe/kloopy only the
maintainers can start builds, so without a fork GitHub refuses ("You can't start builds in …").

In the firmware window, choose **Build your own, or Ploopy's original firmware**, then **Set Up Building…** and
**GitHub Actions**. Kloopy shows which of these steps is next:

1. Install the GitHub CLI: `winget install --id GitHub.cli -e`. Then open a new PowerShell window.
2. Log in with your free GitHub account: `gh auth login`.
3. Make your fork: `gh repo fork tripbe/kloopy --clone=false`. Enter its name in Kloopy, usually `<your name>/kloopy`, and
   click **Use This Copy**.
4. Allow builds there: open the **Actions** page of your fork and enable them. GitHub switches them off in new forks.
5. Bring your fork up to date before you build later on: `gh repo sync <your name>/kloopy`. It doesn't follow Kloopy by
   itself.

Then choose **GitHub Actions (cloud)** at **Build with**. The installed app builds what is on your fork's main branch, so not
what is still on another branch here.

## If something is missing

- **"Virtualization is off" or "WSL requires the Virtual Machine Platform":** Docker Desktop says so until Windows has been
  restarted, even if everything is right. Restart first. If it still says so, open Task Manager → Performance → CPU:
  "Virtualization" must be "Enabled". If it isn't, switch it on in the PC's BIOS or UEFI.
- **Kloopy only offers GitHub Actions at "Build with", or terminal windows keep opening:** that is the installed app, still
  running in the system tray. Quit it with its tray icon, then start the one from the `kloopy` folder again.
- **"You can't start builds in …":** Kloopy isn't using your own fork. See [Without Docker](#without-docker-build-on-github),
  step 3.
- **The container can't be chosen at "Build with":** start Docker Desktop, then Kloopy again. **Set Up Building…** shows
  what is missing.
- **"This Kloopy folder is a git worktree"** (older versions: "too many colons"): use a normal copy, made with `git clone`.

## Updating and removing

- **Update:** `git pull` in the `kloopy` folder, then the `pip install` line from step 2 again.
- **Remove the QMK source:** delete the folder `%LOCALAPPDATA%\kloopy\qmk-container`.
- **Remove the build container:** in Docker Desktop, under **Images**, delete `ghcr.io/qmk/qmk_cli`.
- **Remove everything:** also delete the `kloopy` folder, and uninstall Docker Desktop in Windows' settings.

Kloopy downloads the source and the container again when you build the next time.
