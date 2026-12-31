# Windows (.exe)

AutoBangumi runs on Windows 10 and 11 (64-bit) as one file, `AutoBangumi.exe`. You do not need Docker, Python or Node.js.

## Install and start

1. Start a downloader. AutoBangumi expects [qBittorrent](https://www.qbittorrent.org/download) with its Web UI turned on (**Tools → Options → Web UI**, port `8080`).
2. Download `AutoBangumi.exe` from the [Releases page](https://github.com/bahattab/Auto-Bangumi/releases).
3. Double-click it. Your browser opens `http://127.0.0.1:7892` and shows the setup wizard.

A console window stays open while AutoBangumi runs. Close it, or press `Ctrl+C`, to stop. If you start the file a second time, it only opens the browser.

::: tip SmartScreen
The file has no code-signing certificate, so Windows can show "Windows protected your PC". Compare the SHA-256 checksum with the one on the Releases page, then select **More info → Run anyway**:

```powershell
Get-FileHash .\AutoBangumi.exe -Algorithm SHA256
```
:::

## Files and settings

Settings, the database, logs and your plugins are in `%LOCALAPPDATA%\AutoBangumi`. Back up this folder to keep them.

Set these environment variables before the start to change a default:

| Variable | Default | Function |
| --- | --- | --- |
| `AB_HOME` | `%LOCALAPPDATA%\AutoBangumi` | Folder for settings and data |
| `HOST` | `127.0.0.1` | Listening address. `0.0.0.0` lets other devices on your network connect |
| `AB_NO_BROWSER` | not set | `1` = do not open the browser |
| `AB_DOWNLOADER_HOST` | `127.0.0.1:8080` | Downloader address, first start only |
| `AB_DOWNLOAD_PATH` | `%USERPROFILE%\Downloads\Bangumi` | Download folder, first start only |

## Start with Windows

Press `Win+R`, enter `shell:startup`, and put a shortcut to `AutoBangumi.exe` in the folder that opens.

## Update

Stop AutoBangumi, replace `AutoBangumi.exe` with the new version and start it again. Your settings stay. The in-app update is for Docker and does not change the `.exe`.

## Build it yourself

Install [uv](https://docs.astral.sh/uv/), Node.js 24 and pnpm, then run this in the repository. The result is `dist\AutoBangumi.exe`.

```powershell
powershell -ExecutionPolicy Bypass -File windows\build.ps1
```
