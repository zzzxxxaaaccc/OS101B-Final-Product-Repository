import * as vscode from 'vscode';
import * as cp from 'child_process';
import * as path from 'path';
import * as fs from 'fs';

/** Prefix the Python engine puts in front of every protocol line on stdout. */
const PREFIX = '@@LP@@ ';

interface ReloadMetrics {
    cycle: number;
    framework: string;
    kind: string;
    reload_latency_ms: number;
    save_to_render_ms: number | null;
    cpu_percent: number;
    rss_mb: number;
    peak_rss_mb: number;
    state_captured: number;
    state_restored: number;
    state_retention_pct: number | null;
    neutralized_exits: number;
}

interface EngineEvent {
    event: string;
    [key: string]: any;
}

let output: vscode.OutputChannel;
let statusItem: vscode.StatusBarItem;
let diagnostics: vscode.DiagnosticCollection;
let session: PreviewSession | undefined;
let lastMetrics: ReloadMetrics | undefined;
let extensionRoot = '';

// ───────────────────────────── helpers ─────────────────────────────

function cfg(): vscode.WorkspaceConfiguration {
    return vscode.workspace.getConfiguration('pythonLivePreview');
}

function pythonPath(): string {
    const own = (cfg().get<string>('pythonPath') ?? '').trim();
    if (own) { return own; }
    const ms = vscode.workspace.getConfiguration('python').get<string>('defaultInterpreterPath');
    return ms && ms !== 'python' ? ms : 'python';
}

function engineEnv(): NodeJS.ProcessEnv {
    const engineDir = path.join(extensionRoot, 'engine');
    const existing = process.env['PYTHONPATH'];
    return {
        ...process.env,
        PYTHONPATH: existing ? engineDir + path.delimiter + existing : engineDir,
        PYTHONUNBUFFERED: '1',
        PYTHONIOENCODING: 'utf-8',
    };
}

function baseArgs(target: string): string[] {
    const c = cfg();
    const args = ['-u', '-m', 'live_preview', target, '--framework', c.get<string>('framework') ?? 'auto',
        '--debounce-ms', String(c.get<number>('debounceMs') ?? 40)];
    if (c.get<boolean>('alwaysOnTop') ?? true) { args.push('--topmost'); }
    if (c.get<boolean>('forcePolling') ?? false) { args.push('--poll'); }
    return args;
}

function setStatus(text: string, tooltip?: string, error = false): void {
    statusItem.text = text;
    statusItem.tooltip = tooltip;
    statusItem.backgroundColor = error ? new vscode.ThemeColor('statusBarItem.errorBackground') : undefined;
    statusItem.show();
}

/** Splits a child-process stream into lines, calling back for every complete line. */
function lineReader(onLine: (line: string) => void): (chunk: Buffer) => void {
    let buf = '';
    return (chunk: Buffer) => {
        buf += chunk.toString('utf8');
        let idx: number;
        while ((idx = buf.indexOf('\n')) >= 0) {
            onLine(buf.slice(0, idx).replace(/\r$/, ''));
            buf = buf.slice(idx + 1);
        }
    };
}

function parseEvent(line: string): EngineEvent | undefined {
    if (!line.startsWith(PREFIX)) { return undefined; }
    try {
        return JSON.parse(line.slice(PREFIX.length)) as EngineEvent;
    } catch {
        return undefined;
    }
}

function fmtMetrics(m: ReloadMetrics): string {
    const retention = m.state_retention_pct === null ? 'n/a' : `${m.state_retention_pct}%`;
    return [
        `framework          : ${m.framework}`,
        `outcome            : ${m.kind}`,
        `reload latency     : ${m.reload_latency_ms} ms`,
        `save → render      : ${m.save_to_render_ms ?? 'n/a'} ms`,
        `CPU during reload  : ${m.cpu_percent} %`,
        `memory (RSS/peak)  : ${m.rss_mb} / ${m.peak_rss_mb} MB`,
        `state retention    : ${m.state_restored}/${m.state_captured} (${retention})`,
        `exit calls removed : ${m.neutralized_exits}`,
    ].join('\n');
}

// ───────────────────────────── session ─────────────────────────────

class PreviewSession {
    private proc: cp.ChildProcess | undefined;
    private stopping = false;
    readonly dir: string;

    constructor(readonly target: string) {
        this.dir = path.dirname(target);
    }

    start(): void {
        const py = pythonPath();
        const args = [...baseArgs(this.target), '--managed'];
        output.appendLine(`$ ${py} ${args.join(' ')}`);
        setStatus('$(sync~spin) Live Preview: starting…');

        const proc = cp.spawn(py, args, { cwd: this.dir, env: engineEnv(), windowsHide: true });
        this.proc = proc;

        const onOut = lineReader(line => this.onLine(line));
        proc.stdout?.on('data', onOut);
        proc.stderr?.on('data', (c: Buffer) => output.append(c.toString('utf8')));
        proc.on('error', err => {
            output.appendLine(`[engine] failed to start: ${err.message}`);
            setStatus('$(error) Live Preview: cannot start Python', err.message, true);
            void vscode.window.showErrorMessage(
                `Python Live Preview could not start '${py}'. Set "pythonLivePreview.pythonPath".`);
        });
        proc.on('exit', (code, signal) => {
            output.appendLine(`[engine] exited (code=${code}, signal=${signal})`);
            const wasStopping = this.stopping;
            if (session === this) { session = undefined; }
            diagnostics.clear();
            if (wasStopping || code === 0) {
                statusItem.hide();
            } else {
                setStatus('$(circle-slash) Live Preview stopped', `exit code ${code}`, code !== null && code !== 0);
            }
        });
    }

    send(command: 'reload' | 'force' | 'stop'): void {
        if (this.proc?.stdin?.writable) {
            this.proc.stdin.write(command + '\n');
        }
    }

    stop(): void {
        this.stopping = true;
        this.send('stop');
        const p = this.proc;
        setTimeout(() => { if (p && p.exitCode === null) { p.kill(); } }, 1500);
    }

    private onLine(line: string): void {
        const ev = parseEvent(line);
        if (!ev) {
            output.appendLine(line);                        // plain application output (print(), etc.)
            return;
        }
        switch (ev.event) {
            case 'ready':
                output.appendLine(`[engine] ready: ${ev.framework} · watcher=${ev.watcher}`);
                break;
            case 'reloading':
                setStatus('$(sync~spin) Reloading…');
                break;
            case 'reloaded': {
                const m = ev.metrics as ReloadMetrics;
                lastMetrics = m;
                diagnostics.clear();
                setStatus(`$(zap) ${m.reload_latency_ms.toFixed(0)} ms · ${m.framework}`,
                    'Python Live Preview — click for metrics');
                output.appendLine(`[reload #${m.cycle}] ${m.reload_latency_ms} ms, ` +
                    `state ${m.state_restored}/${m.state_captured}`);
                break;
            }
            case 'error':
                this.onError(ev);
                break;
            case 'restart':
                output.appendLine(`[engine] framework changed ${ev.from} → ${ev.to}; restarting host`);
                setStatus('$(sync~spin) Switching framework…');
                break;
            case 'fatal':
                output.appendLine(`[engine] FATAL: ${ev.message}`);
                setStatus('$(error) Live Preview: fatal error', String(ev.message), true);
                void vscode.window.showErrorMessage(String(ev.message), 'Install Dependencies')
                    .then(choice => {
                        if (choice) { void vscode.commands.executeCommand('pythonLivePreview.installDependencies'); }
                    });
                break;
            default:
                break;
        }
    }

    private onError(ev: EngineEvent): void {
        if (ev.metrics) { lastMetrics = ev.metrics as ReloadMetrics; }
        const line: number | null = typeof ev.line === 'number' ? ev.line : null;
        const label = ev.kind === 'syntax' ? 'Syntax error' : ev.kind === 'runtime' ? 'Runtime error' : 'Preview error';
        setStatus(`$(error) ${label}${line ? ` · line ${line}` : ''}`, String(ev.message), true);
        output.appendLine(`[${label}] ${ev.message}`);
        if (ev.traceback) { output.appendLine(String(ev.traceback)); }

        const l = Math.max(0, (line ?? 1) - 1);
        const col = Math.max(0, (typeof ev.column === 'number' ? ev.column : 1) - 1);
        const diag = new vscode.Diagnostic(
            new vscode.Range(l, col, l, 1000),
            String(ev.message),
            vscode.DiagnosticSeverity.Error);
        diag.source = 'Python Live Preview';
        diagnostics.set(vscode.Uri.file(this.target), [diag]);
    }
}

// ───────────────────────────── commands ─────────────────────────────

async function startPreview(): Promise<void> {
    const editor = vscode.window.activeTextEditor;
    if (!editor || editor.document.languageId !== 'python') {
        void vscode.window.showWarningMessage('Open a Python (Tkinter / PyQt) file first.');
        return;
    }
    if (editor.document.isUntitled) {
        void vscode.window.showWarningMessage('Save the file before starting the live preview.');
        return;
    }
    if (editor.document.isDirty) { await editor.document.save(); }
    session?.stop();
    session = new PreviewSession(editor.document.fileName);
    session.start();
}

function stopPreview(): void {
    if (!session) {
        void vscode.window.showInformationMessage('No live preview is running.');
        return;
    }
    session.stop();
}

function refreshPreview(): void {
    if (!session) {
        void vscode.window.showInformationMessage('Start the live preview first.');
        return;
    }
    session.send('force');
}

function showMetrics(): void {
    output.show(true);
    output.appendLine('─── Last reload metrics ───');
    output.appendLine(lastMetrics ? fmtMetrics(lastMetrics) : 'No reload has completed yet.');
}

function installDependencies(): void {
    const term = vscode.window.createTerminal('Python Live Preview');
    const req = path.join(extensionRoot, 'engine', 'requirements.txt');
    term.show();
    term.sendText(`"${pythonPath()}" -m pip install -r "${req}"`);
}

async function runBenchmark(): Promise<void> {
    const editor = vscode.window.activeTextEditor;
    if (!editor || editor.document.languageId !== 'python' || editor.document.isUntitled) {
        void vscode.window.showWarningMessage('Open the saved Python GUI file you want to benchmark.');
        return;
    }
    if (editor.document.isDirty) { await editor.document.save(); }
    const target = editor.document.fileName;
    const cycles = cfg().get<number>('benchmarkCycles') ?? 30;
    const folder = path.join(path.dirname(target), '.live-preview');
    fs.mkdirSync(folder, { recursive: true });
    const stamp = new Date().toISOString().replace(/[:.]/g, '-');
    const csv = path.join(folder, `benchmark-${path.basename(target, '.py')}-${stamp}.csv`);

    // A running preview would fight for the display; benchmark uses its own temp copy.
    const args = [...baseArgs(target), '--benchmark', String(cycles), '--metrics', csv];
    output.show(true);
    output.appendLine(`$ ${pythonPath()} ${args.join(' ')}`);

    await vscode.window.withProgress(
        { location: vscode.ProgressLocation.Notification, title: `Benchmarking (${cycles} cycles)…`, cancellable: true },
        (_progress, token) => new Promise<void>(resolve => {
            const proc = cp.spawn(pythonPath(), args, { cwd: path.dirname(target), env: engineEnv(), windowsHide: true });
            token.onCancellationRequested(() => proc.kill());
            let summary: any;
            proc.stdout?.on('data', lineReader(line => {
                const ev = parseEvent(line);
                if (!ev) { output.appendLine(line); return; }
                if (ev.event === 'benchmark_done') { summary = ev.summary; }
                if (ev.event === 'fatal') { output.appendLine(`FATAL: ${ev.message}`); }
            }));
            proc.stderr?.on('data', (c: Buffer) => output.append(c.toString('utf8')));
            proc.on('exit', async () => {
                if (summary) {
                    output.appendLine('─── Benchmark summary ───');
                    output.appendLine(JSON.stringify(summary, null, 2));
                    output.appendLine(`CSV: ${csv}`);
                    const doc = await vscode.workspace.openTextDocument(
                        { content: JSON.stringify(summary, null, 2), language: 'json' });
                    await vscode.window.showTextDocument(doc, { preview: false, viewColumn: vscode.ViewColumn.Beside });
                } else {
                    void vscode.window.showWarningMessage('Benchmark ended without a summary. See the output panel.');
                }
                resolve();
            });
        }));
}

// ───────────────────────────── activation ─────────────────────────────

export function activate(context: vscode.ExtensionContext): void {
    extensionRoot = context.extensionPath;
    output = vscode.window.createOutputChannel('Python Live Preview');
    diagnostics = vscode.languages.createDiagnosticCollection('python-live-preview');
    statusItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 50);
    statusItem.command = 'pythonLivePreview.showMetrics';

    context.subscriptions.push(
        output, diagnostics, statusItem,
        vscode.commands.registerCommand('pythonLivePreview.start', startPreview),
        vscode.commands.registerCommand('pythonLivePreview.stop', stopPreview),
        vscode.commands.registerCommand('pythonLivePreview.refresh', refreshPreview),
        vscode.commands.registerCommand('pythonLivePreview.showMetrics', showMetrics),
        vscode.commands.registerCommand('pythonLivePreview.benchmark', runBenchmark),
        vscode.commands.registerCommand('pythonLivePreview.installDependencies', installDependencies),
        // The engine watches the folder itself; this nudge makes saves instant and
        // works even if the OS file-watcher is slow.
        vscode.workspace.onDidSaveTextDocument(doc => {
            if (session && doc.languageId === 'python' &&
                path.resolve(doc.fileName).startsWith(path.resolve(session.dir))) {
                session.send(path.resolve(doc.fileName) === path.resolve(session.target) ? 'reload' : 'force');
            }
        }),
    );
}

export function deactivate(): void {
    session?.stop();
}
