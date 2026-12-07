import * as vscode from "vscode";
import { Place } from "./model";

/** Returns the URI of a place under the analyzed root, which the server names as a URI. */
export function placeUri(root: string, place: Place): vscode.Uri {
  const base = vscode.Uri.parse(root);
  return base.with({ path: `${base.path}/${place.path}` });
}

export function placeLocation(root: string, place: Place): vscode.Location {
  return new vscode.Location(placeUri(root, place), new vscode.Position(place.line - 1, 0));
}

/** Opens a place in the editor group that holds source files, not on top of a panel. */
export async function openPlace(root: string, place: Place, column?: vscode.ViewColumn): Promise<void> {
  const position = new vscode.Position(place.line - 1, 0);
  await vscode.window.showTextDocument(placeUri(root, place), {
    selection: new vscode.Range(position, position),
    viewColumn: column,
    preview: true,
  });
}
