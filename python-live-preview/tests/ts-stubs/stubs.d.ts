// Minimal offline stand-ins used ONLY to type-check src/extension.ts without @types/*.
declare namespace NodeJS { interface ProcessEnv { [k: string]: string | undefined } }
declare const process: any;
declare function setTimeout(fn: () => void, ms: number): any;
declare class Buffer { toString(enc?: string): string }
declare module 'vscode' {
  export type ExtensionContext = any; export type StatusBarItem = any;
  export type OutputChannel = any; export type DiagnosticCollection = any;
  export interface WorkspaceConfiguration { get<T>(key: string): T | undefined }
  export const window: {
    activeTextEditor: any;
    showWarningMessage(...a: any[]): Promise<string | undefined>;
    showErrorMessage(...a: any[]): Promise<string | undefined>;
    showInformationMessage(...a: any[]): Promise<string | undefined>;
    createOutputChannel(n: string): any; createStatusBarItem(a: any, p: number): any;
    createTerminal(n: string): any; showTextDocument(d: any, o?: any): Promise<any>;
    withProgress<T>(o: any, task: (progress: any, token: any) => Promise<T>): Promise<T>;
  };
  export const workspace: {
    getConfiguration(s?: string): WorkspaceConfiguration;
    onDidSaveTextDocument(cb: (doc: any) => any): any;
    openTextDocument(o: any): Promise<any>;
  };
  export const commands: { registerCommand(c: string, cb: (...a: any[]) => any): any; executeCommand(c: string, ...a: any[]): Promise<any> };
  export const languages: { createDiagnosticCollection(n: string): any };
  export const ThemeColor: any; export const Range: any; export const Diagnostic: any; export const Uri: any;
  export const DiagnosticSeverity: any; export const StatusBarAlignment: any;
  export const ProgressLocation: any; export const ViewColumn: any;
}
declare module 'child_process' {
  export interface ChildProcess { stdin: any; stdout: any; stderr: any; exitCode: number | null;
    on(ev: string, cb: (...a: any[]) => void): any; kill(): any }
  export function spawn(cmd: string, args: string[], opts?: any): ChildProcess;
}
declare module 'path' {
  export function dirname(p: string): string; export function basename(p: string, ext?: string): string;
  export function join(...p: string[]): string; export function resolve(...p: string[]): string;
  export const delimiter: string;
}
declare module 'fs' { export function mkdirSync(p: string, o?: any): void }
