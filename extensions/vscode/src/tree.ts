import * as vscode from "vscode";

export interface RowOptions {
  description?: string;
  icon?: string;
  color?: string;
  tooltip?: string | vscode.MarkdownString;
  /** `viewItem` of the row, which the menus of `package.json` test. */
  context?: string;
  expanded?: boolean;
}

/**
 * One row of the Dashboard, Endpoints or Plugins view.
 *
 * `id` stays the same across refreshes, so a view keeps what is expanded and selected.
 * `data` is what the commands of the row work on.
 */
export class Row<T = unknown> extends vscode.TreeItem {
  parent?: Row<T>;

  constructor(
    id: string,
    label: string | vscode.TreeItemLabel,
    readonly children: Row<T>[] = [],
    options: RowOptions = {},
    readonly data?: T,
  ) {
    super(
      label,
      children.length === 0
        ? vscode.TreeItemCollapsibleState.None
        : options.expanded
          ? vscode.TreeItemCollapsibleState.Expanded
          : vscode.TreeItemCollapsibleState.Collapsed,
    );
    this.id = id;
    for (const child of children) {
      child.parent = this;
    }
    this.description = options.description;
    this.tooltip = options.tooltip;
    this.contextValue = options.context;
    if (options.icon) {
      this.iconPath = new vscode.ThemeIcon(
        options.icon,
        options.color ? new vscode.ThemeColor(options.color) : undefined,
      );
    }
  }

  /** Makes a click on the row run a command. */
  runs(command: string, title: string, ...args: unknown[]): this {
    this.command = { command, title, arguments: args };
    return this;
  }
}

/** Feeds a tree view with rows; `show` replaces what it lists. */
export class RowTree<T = unknown> implements vscode.TreeDataProvider<Row<T>> {
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.changed.event;
  private roots: Row<T>[] = [];

  show(roots: Row<T>[]): void {
    this.roots = roots;
    this.changed.fire();
  }

  getTreeItem(row: Row<T>): vscode.TreeItem {
    return row;
  }

  getChildren(row?: Row<T>): Row<T>[] {
    return row ? row.children : this.roots;
  }

  getParent(row: Row<T>): Row<T> | undefined {
    return row.parent;
  }

  /** Every row of the tree, parents before their children. */
  rows(): Row<T>[] {
    const all: Row<T>[] = [];
    const walk = (rows: Row<T>[]): void => {
      for (const row of rows) {
        all.push(row);
        walk(row.children);
      }
    };
    walk(this.roots);
    return all;
  }
}
