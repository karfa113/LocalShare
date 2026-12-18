# LocalShare product site

A static website (plain HTML, CSS and JS, no build step) that showcases LocalShare:
hero, how it works, interactive demo with sample files, how to use, when to use,
download links, and FAQ. Fonts are bundled locally, so it works offline.

## Deploy on GitHub Pages (about 5 minutes)

The site lives in this repository's `docs/` folder, so it deploys straight from the project - no separate repo needed.

1. Push the project to GitHub (for example `YOUR-USERNAME/localshare`).
2. In the repo go to **Settings → Pages**. Under *Build and deployment* choose
   **Deploy from a branch**, branch `main`, folder **`/docs`**, then **Save**.
3. After about a minute the site is live at `https://YOUR-USERNAME.github.io/localshare/`.

The `docs/.nojekyll` file is already there, so files are served as-is. All paths in the site are relative, so it also works under a repository sub-path.

*Optional:* if you prefer a separate site repo (`localshare-site`), copy this folder's contents to its root and deploy from `/ (root)` instead.

## Connect the download buttons

Open `app.js` and edit the first line:

```js
var REPO = 'YOUR-USERNAME/localshare';   // the repo that holds your releases
```

Until you replace the placeholder, the download buttons show a reminder instead of a broken link.

Then create a release in that repo (**Releases → Draft a new release**) and attach files with
exactly these names, or change the names in `index.html` (`data-asset="..."`):

| File name | What it is |
| --- | --- |
| `LocalShare.exe` | Windows app (`python desktop/build.py` on Windows → `dist/LocalShare.exe`) |
| `LocalShare-macOS.zip` | macOS source package (run with Python 3.12+; no standalone app yet) |
| `LocalShare-Linux.zip` | Linux binary (build on Linux) |
| `app-release.apk` | Android app (`android/gradlew assembleRelease`; rename it to `LocalShare.apk` on upload if you prefer) |

Only list a platform once you have actually built and tested that download.

## Custom domain (optional)

Add a file named `CNAME` containing your domain, then set the domain under **Settings → Pages**.

## Edit the site

- Text: `index.html`. Colors and sizes: the variables at the top of `styles.css`.
- Demo files: the `FILES` list in `app.js`. The demo uses pretend data and never touches real files.
- Preview locally: `python -m http.server 8000` in this folder, then open http://localhost:8000
