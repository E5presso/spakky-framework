import * as vscode from "vscode";
import { language, t } from "./text";

const NONCE_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";
const NONCE_LENGTH = 32;
const BASE_STYLE = "base.css";
const CODICON_STYLE = "codicon.css";

function nonce(): string {
  return Array.from({ length: NONCE_LENGTH }, () => NONCE_LETTERS[Math.floor(Math.random() * NONCE_LETTERS.length)]).join(
    "",
  );
}

/** Folder of the pages' own styles and scripts. */
export function mediaRoot(extensionUri: vscode.Uri): vscode.Uri {
  return vscode.Uri.joinPath(extensionUri, "media");
}

/** Folder of the icon font the pages share with the editor. */
export function codiconRoot(extensionUri: vscode.Uri): vscode.Uri {
  return vscode.Uri.joinPath(extensionUri, "node_modules", "@vscode", "codicons", "dist");
}

/** Folder of the Spakky mark the pages draw next to their title. */
export function imageRoot(extensionUri: vscode.Uri): vscode.Uri {
  return vscode.Uri.joinPath(extensionUri, "images");
}

/** The folders a page may load from, and nothing else. */
export function pageOptions(extensionUri: vscode.Uri): vscode.WebviewOptions {
  return {
    enableScripts: true,
    localResourceRoots: [mediaRoot(extensionUri), codiconRoot(extensionUri), imageRoot(extensionUri)],
  };
}

export interface Page {
  title: string;
  /** Style sheet of the page in `media/`, loaded after the shared `base.css`. */
  style: string;
  /** Script of the page in `media/`. */
  script: string;
  /** English words the script shows; it receives them in the chosen language. */
  words: readonly string[];
}

/**
 * The HTML every Spakky page starts from.
 *
 * Nothing loads but the extension's own styles, images, the icon font and the one script that
 * carries the nonce; the page gets its content as messages and its words as an attribute.
 */
export function pageShell(webview: vscode.Webview, extensionUri: vscode.Uri, page: Page): string {
  const script = nonce();
  const words = Object.fromEntries(page.words.map((text) => [text, t(text)]));
  const strings = JSON.stringify(words).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
  const uri = (folder: vscode.Uri, file: string) => webview.asWebviewUri(vscode.Uri.joinPath(folder, file));
  const media = mediaRoot(extensionUri);
  return `<!DOCTYPE html>
<html lang="${language()}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${webview.cspSource}; font-src ${webview.cspSource}; img-src ${webview.cspSource}; script-src 'nonce-${script}';">
  <link rel="stylesheet" href="${uri(codiconRoot(extensionUri), CODICON_STYLE)}">
  <link rel="stylesheet" href="${uri(media, BASE_STYLE)}">
  <link rel="stylesheet" href="${uri(media, page.style)}">
  <title>${page.title.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</title>
</head>
<body data-strings="${strings}">
  <main id="root"></main>
  <script nonce="${script}" src="${uri(media, page.script)}"></script>
</body>
</html>`;
}
