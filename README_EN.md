# BackUp Studio 2.9.0

A local Windows app for comparing folders, backing up selected files, restoring them and cleaning up the backup.

## Download from GitHub

Get the latest ready-to-run build from
[GitHub Releases](https://github.com/rilim/BackUp-Studio/releases/latest):
download **BackUp_Studio_Windows_x64.zip**, extract the whole ZIP and run
`BackUpStudio\BackUpStudio.exe`. No Python installation is needed. Settings, history
and existing backups are kept in `%LOCALAPPDATA%\BackUpStudio`, so you can extract a
new version into a new folder and delete the old folder.

## Changes in 2.9.0

- **Backup integrity check.** On the Backup page, "Verify backup integrity" reads the
  whole backup and compares each file with the SHA-256 sums of earlier scans. If the
  content changed although size and timestamps are the same (disk or transfer fault),
  the file is reported as corrupted; the next scan shows it as changed so it can be
  copied from the source again. Files that disappeared from the backup, were changed
  in the usual way or are not indexed yet are listed separately. The backup is only
  read; the result is recorded in the activity history ("Backup verification"). A
  Full scan creates the index.
- **Stale backup reminder.** On start-up, when the backup of the selected folders has
  not been updated for longer than the limit, the status line shows e.g. "Last
  successful backup: 2026-11-06 (23 days ago)". A backup counts as updated after a
  successful backup or a scan with nothing left to copy. Set the limit in Settings
  ("Backup reminder", default 7 days, 0 = off).
- **Sharp on every monitor.** The app uses Windows *per-monitor v2* DPI awareness:
  moving the window to a monitor with another scale (e.g. 100 % and 150 %) redraws it
  at the new size instead of stretching and blurring it. The comparison, selection and
  status are kept; the redraw waits for running work and open dialogs.
- Every message, including folder and operation-stage errors, is translated to
  English; a new test makes sure no Lithuanian message is left untranslated.
- Code structure: the interface is split into modules (`ui_theme`, `ui_dialogs`,
  `ui_filelist`, `ui_settings`, `ui_history`) and the packaged module list lives in one
  place (`packaging/versioning.py`).

## Previous changes in 2.8.0

- New **folder tree view**: the "▸ Folder tree" button above the file list groups the
  differences by folder ("☰ List view" returns to the flat list). Each folder shows how
  many visible items it contains; right-click to expand or collapse all folders. The
  Expand list window keeps the same hierarchy and open state. Search, filters and
  checkmarks work in both views.
- When the backup copy of a modified file is newer than the source, the status reads
  **"Backup is newer"** and File details warns you to check which version you need
  before overwriting.
- Faster scans: files whose difference is evident without reading them (present on one
  side only, or with different sizes) are no longer read while scanning – they are only
  opened to confirm they are accessible. Their content is SHA-256 verified while it is
  copied or archived, and the written copy is read back and must match. The status line
  shows "evident differences (not read)".
- The scan cache is no longer discarded because of individual unreadable files:
  verified hashes are kept and entries below unreadable folders are preserved for later.
- Read errors are matched to rows faster in large trees.
- File type icons and checkboxes are drawn as vector shapes at the display scale, so
  they stay sharp at 125–200 %.
- If the settings file cannot be read, it is kept as `settings.corrupt-<date>.json`
  before defaults are used, and the message shows where.
- BackUpStudio.exe Properties → Details shows the real application version.

## Previous changes in 2.7.0

Backup cleanup now removes empty OneDrive folders. OneDrive marks a synced folder
read-only about 20 seconds after syncing it, and Windows refuses to remove such a
folder ("Access is denied"). After revalidating the folder, only that attribute is
cleared and removal is retried; if it still fails, the attribute is restored.
Only empty folders are removed and ACLs are never changed.

Old version cleanup: Activity history → Manage versions…. Settings define how many
recent runs are always kept and the age (days) and size (GB) limits. The most
recent runs are never deleted; older runs are deleted when they exceed the age or
size limit, or all of them when neither limit is set. Only whole runs created by
the program are deleted; the newest, unfinished, changed or link-containing runs stay.

The cleanup window shows each run's folder, start and finish time and its files,
with horizontal scrolling; Open folder opens it. For backup-cleanup archives it
checks by content whether each file still exists in the source or backup and shows
"Only in archive" or the identical file's location. Deletion requires confirmation
and is recorded in the activity history. With "Offer cleanup after each operation"
the same review appears when limits are exceeded; versions are never deleted on their own.

Window, row, sidebar, column and dialog sizes follow the Windows display scale
(125 %, 150 % ...) without exceeding the screen. Compact mode uses slimmer buttons
and margins, so the file list keeps at least five rows. Activity history buttons
always stay visible. Statistic cards also count folders; the active card filter is
highlighted, and clicking it again or "✕ Show all differences" restores the full list.

## Earlier 2.6.0 changes

Scan differences now reuses separate SHA-256 hashes for source and backup files
whose identity, size and timestamps are unchanged. Cached files are still opened
and their first byte is read so newly inaccessible files are reported. New and
changed files are fully hashed. Full scan reads every file and refreshes the
cache; use it periodically to catch content changes that preserve metadata.
The first scan also reads every file. After an interrupted scan, the same button
offers Scan again. File-row checkboxes and icons have a 12-pixel internal inset.

## Previous changes in 2.5.0

Backup, Restore and Backup cleanup share the same list layout. Restore options
and the cleanup explanation are inside the folder panel; compact statistics
leave more room for rows. Compact mode also considers actual remaining table
space. The list fills available space and scrolls without growing with its data;
Expand list still opens a separate resizable window. The fixed details strip
does not grow when a file is selected.

Both tables now use built-in icons for folders, PDF, documents, spreadsheets,
slides, text, images, audio, video, archives, code, applications and generic files.
Icons depend on the filename extension and do not open files or call the shell.
Unknown unreadable objects use a generic icon. Cached images are shared by rows.
The checkbox remains to the left of the type icon and path. Clicking an icon or
path focuses the row; the checkbox and Space toggle selection. Double-clicking
retains its previous behavior. Both themes/languages, filters, export, independent
column widths and horizontal scrolling remain. File-operation code is unchanged.

## Previous changes in 2.4.4

Fixed the column-controller event registration error that prevented 2.4.3 from
starting. Tk treats dot-prefixed binding tags as window names; the controller
now uses a unique class tag with a non-dot prefix. Column resizing is retained.

## Previous changes in 2.4.3

Dragging a separator resizes only that column in both file tables. Other widths
stay fixed; overflowing columns are accessible with horizontal scrolling. Widths
and horizontal position survive filtering, sorting, row selection and refreshes.
The main and expanded tables each remember their widths for the current session,
including page/theme changes and reopening the expanded list. A restart uses the
defaults. Initially the path column fills the viewport until any column is
manually resized; window resizing then preserves the user's chosen widths.

## Previous changes in 2.4.2

Sidebar navigation retains its background, text and border colors during scans
and file operations. The selected page stays highlighted and other pages keep
their usual colors. Navigation is still disabled while busy, in both themes.
Other disabled action buttons keep their existing styling.

## Previous changes in 2.4.1

Paths are displayed without the technical `\\?\` prefix in folder/exclusion
entries, progress, confirmations, issues, history, copied errors and exported
logs. UNC paths use the usual `\\server\share` form. Quoted/escaped paths inside
Windows errors are made readable too. Old history files are preserved; their
display and exported copy are cleaned. Internal long-path I/O and file-operation
behavior are unchanged.

## Previous changes in 2.4.0

Individual read errors no longer block other verified files. Unreadable entries
remain visible and disabled; use the Read issues filter or File details. An
unreadable branch and its parent directories are protected, while readable siblings
remain actionable. Root scan/identity failures still block the entire operation.

After a verified archive has been saved, Windows cleanup can clear a file's
read-only attribute and retry removal. Other flags and ACLs are preserved; if the
same file survives failure or cancellation, its read-only flag is restored.

The issues window has a scrollbar, error count and Copy errors button. The
exclusions window has search, both scrollbars and total/visible/selected counts.
Windows automatically excludes top-level System Volume Information and $RECYCLE.BIN
on both sides; these rules are displayed in the exclusions window. Nested ordinary
folders with these names are not automatically excluded.

History distinguishes scan-protected entries from execution failures and records
their paths/reasons. Unknown contents of an unreadable folder are not counted as
known files. Antivirus protection is never bypassed.

When the backup is an entire drive (e.g. `U:\`), choose a version folder outside
both working drives in Settings before archiving. Removing only empty folders
does not require an archive.

## Previous changes in 2.3.0

Exclusions now accept literal names such as `2010 - Yes [EP]`, Unicode and
punctuation without treating square brackets as patterns. Windows I/O uses a
consistent extended-path format for long paths. Archive containment no longer
compares inconsistent resolved forms of a missing file path. Shared archive
parents are created before parallel workers start. Symlink/junction checks remain.

An empty folder temporarily reported as nonempty is retried after checking its
contents again. Real remaining contents are preserved. Errors report the operation
stage and path; exported logs include system error codes. Failed archiving explains
why a parent folder was kept.

Extract the complete new ZIP into a separate folder. The app should display
**2.9.0**. Settings and existing backups are preserved. The same version appears
in BackUpStudio.exe under Properties → Details.

## Start without installing Python

Extract **BackUp_Studio_Windows_x64.zip** completely, then open `BackUpStudio/BackUpStudio.exe`. Keep `_internal` next to the EXE. On Windows 10/11 x64, no Python installation is needed. Use `Demonstracija.bat` to try a temporary sample instead of your own folders.

## Choose the language and appearance

Open **Settings → Language and appearance**, select **English / Lithuanian** and **Light / Dark**, then click **Save settings**. The display changes immediately and your choices are remembered. An existing comparison and its selection stay in place when you change these preferences.
The settings pane scrolls when needed; **Save settings** stays visible at the bottom of the window.
Disabled buttons use a neutral background, readable text, a subtle border and the normal pointer in both themes. Enabled primary actions retain the teal accent.

## Back up, restore and clean up

1. Choose **Backup**, **Restore** or **Backup cleanup** in the sidebar.
2. Select the **Source** and **Backup** folders. Use **Edit exclusions** to omit specific folders and everything inside them on both sides.
3. Click **Scan differences**. Scanning reads and checks file contents without changing either folder.
4. Search or filter the results and select the items you want. The **When selected** column explains the planned action.
5. Click the action button at the bottom and review the confirmation before proceeding.

**Restore** offers missing files only or an option to overwrite existing files. **Backup cleanup** archives selected files before deleting them from the backup. It removes selected folders only when they are empty. **Activity history** shows results and archived versions.

Empty-folder deletion retries follow **Settings → Retry count**, including the first attempt. The default is 3 attempts, with 1- and 2-second pauses. Every attempt rechecks both roots, the target folder's identity and its absence from the source. New or unselected contents are preserved, and **Stop** interrupts the retry wait. Persistent access errors are reported; ACLs are never automatically changed. Read-only file handling is described above.

The version archive is placed next to the backup by default (for example, `Copy.versions`). You can change its location under **Settings**. Existing files can also be archived before overwriting. The program never deletes old versions on its own; review and remove old runs under **Activity history → Manage versions…** (limits: **Settings → Old version retention**).

## Notes

**Expand list** opens a separate resizable/maximizable window. Search, filters,
sorting and checkmarks are shared with the main list; closing it preserves the
selection without rescanning. Switching workspace pages closes this window.
Use **File details** or Enter for details. Both lists scroll without growing with
the number of files. The main information strip has a stable height and scrolls
long descriptions, so selecting a file never shrinks the list. Dark-theme settings
arrows are larger, light-colored and highlighted on hover.

Quick scans reuse SHA-256 hashes where file metadata is unchanged; full scans
read contents on both sides. Selected files and new copies remain checked during
operations. Partial scan failures protect affected paths; root failures block
all actions. Backups stored on the same physical disk do not protect against disk
failure. The Windows EXE package was built on Linux; version 2.7.0 was used and
tested on a Windows 11 PC with OneDrive folders and 125 % display scaling; the 2.8.0
package passed `--self-test` on Windows 11.

The test suite covers file operations, paths, GUI logic, hash cache behavior,
old version cleanup, read-only OneDrive folders and display scaling. On Windows 11
(Python 3.15) 198 of 201 tests pass; 3 are skipped (two need privileges to create
symbolic links, one emulates a non-Windows system).

For complete details, see `Naudojimo_instrukcija.md` (Lithuanian). Source users can run `python main.py` with Python 3.10+ and Tkinter; the Windows EXE package includes its own runtime.
