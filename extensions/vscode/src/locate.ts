import * as fs from "fs";
import * as vscode from "vscode";
import { findServer, ServerLocation } from "./server";

export const CONFIGURATION_SECTION = "spakky";
export const SERVER_SETTING = "languageServer.command";
const SERVER_OVERRIDE_VARIABLE = "SPAKKY_LANGUAGE_SERVER";

/**
 * Finds the `spakky` executable with what this editor window knows; the order is in
 * `findServer`. The language server and every command the views run use the same one.
 */
export function locateSpakky(extensionPath: string): ServerLocation | undefined {
  return findServer({
    override: process.env[SERVER_OVERRIDE_VARIABLE],
    configured: vscode.workspace.getConfiguration(CONFIGURATION_SECTION).get<string>(SERVER_SETTING),
    workspaceFolders: (vscode.workspace.workspaceFolders ?? []).map((folder) => folder.uri.fsPath),
    extensionPath,
    platform: process.platform,
    searchPath: process.env.PATH,
    exists: fs.existsSync,
  });
}
