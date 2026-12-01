/**
 * Windows Hello passkeys for Windows personas (Kuromium.passkey* CDP domain).
 *
 * A Windows persona answers WebAuthn requests with a Windows Hello platform
 * authenticator: discoverable ES256/RS256 credentials, "none" attestation with
 * the persona's Windows Hello AAGUID, UV on every operation, device-bound
 * (BE=BS=0), and a signature counter that starts at 0. The Windows Hello prompt
 * is simulated with human timing; the page only sees its outcome.
 *
 * Credentials live in browser memory only. With a `store`, every new passkey
 * (with its private key) and every counter change is saved before the page sees
 * the result, and the store's records are loaded back on attach. Records are
 * bound to the persona's device (`deviceBinding`); a record from another device
 * is refused, as a Windows Hello key cannot leave its PC.
 *
 * Default answers: get() with a matching passkey is approved; create() is
 * declined unless `allowCreate`; a conditional (autofill) get() waits for
 * `selectAutofill()`. As on Windows, the dialog opens 1-2.5 s after the call and,
 * in real-lifecycle mode (`stripAutomationLifecycle`), takes the foreground: the
 * page gets `blur`, then `focus` just before the promise settles. A page abort
 * settles the promise at once but leaves the dialog open until it is dismissed
 * ("dialogClosed"); meanwhile new requests fail ("busy").
 * With `intercept`, every request waits for approve()/cancel()
 * (e.g. a person answering in a takeover UI; listen with on("request")).
 */

export interface PasskeyRecord {
  version: 1;
  rpId: string;
  credentialId: string;
  userHandle: string;
  userName: string;
  userDisplayName: string;
  algorithm: number;
  /** PKCS#8, base64url. Present on "create" records and in the store. */
  privateKey?: string;
  signCount: number;
  aaguid: string;
  deviceBinding: string;
  createdAt: number;
  lastUsedAt?: number;
}

export interface PasskeyStore {
  load(): PasskeyRecord[] | Promise<PasskeyRecord[]>;
  /** Persist before resolving. "create": full record; "assert": counter / last use update (no private key). */
  save(record: PasskeyRecord, op: "create" | "assert"): void | Promise<void>;
  remove?(credentialId: string): void | Promise<void>;
}

export type PasskeyRequestKind =
  | "create"
  | "get"
  | "conditionalGet"
  | "excluded"
  | "unavailable"
  | "conditionalCreate"
  /** Another Windows Hello dialog is open: the call fails at once. */
  | "busy";

export interface PasskeyRequest {
  requestId: string;
  kind: PasskeyRequestKind;
  rpId: string;
  user?: { name: string; displayName: string };
  candidates: { credentialId: string; userName: string; userDisplayName: string }[];
  /** What the RP asked for: attestation, userVerification, residentKey, authenticatorAttachment, algorithms, extensions, ... */
  options: Record<string, unknown>;
  /** True when the request waits for approve()/cancel() (or selectAutofill()). */
  awaiting: boolean;
}

export interface PasskeyRequestEnded {
  requestId: string;
  outcome: "success" | "cancelled" | "excluded" | "aborted";
  credentialId?: string;
  /** The page aborted while the dialog was up: it stays until dismissed (see "dialogClosed"). */
  dialogOpen: boolean;
}

export interface PasskeyOptions {
  store?: PasskeyStore;
  /** Approve create() without asking (default false: declined after a human-timed pause). */
  allowCreate?: boolean;
  /** Every request waits for approve()/cancel(). */
  intercept?: boolean;
  ackTimeoutMs?: number;
  /** "fast" skips the simulated human timing (tests only). */
  timing?: "human" | "fast";
}

export interface PasskeyInfo {
  available: boolean;
  aaguid: string;
  keyProtection: "vbs" | "tpm" | "software";
  deviceBinding: string;
  credentials: number;
}

interface CdpSession {
  send(method: string, params?: Record<string, unknown>): Promise<any>;
  on(event: string, handler: (params: any) => void): unknown;
}

type Handler<T> = (params: T) => void;

/** Controller bound to one BrowserContext (Playwright). */
export class Passkeys {
  info!: PasskeyInfo;
  /** Store records the browser refused on attach (e.g. bindingMismatch). */
  rejected: { credentialId: string; reason: string }[] = [];

  private session!: CdpSession;
  private readonly created = new Map<string, string>();
  private readonly handlers = {
    request: [] as Handler<PasskeyRequest>[],
    ended: [] as Handler<PasskeyRequestEnded>[],
    dialogClosed: [] as Handler<{ requestId: string }>[],
  };
  private config: Record<string, unknown>;
  private readonly context: any;
  private readonly options: PasskeyOptions;

  private constructor(context: any, options: PasskeyOptions) {
    this.context = context;
    this.options = options;
    this.config = {
      allowCreate: options.allowCreate ?? false,
      intercept: options.intercept ?? false,
      persist: options.store !== undefined,
      ackTimeoutMs: options.ackTimeoutMs ?? 5000,
      timing: options.timing ?? "human",
    };
  }

  static async attach(context: any, options: PasskeyOptions = {}): Promise<Passkeys> {
    const pk = new Passkeys(context, options);
    await pk.bind();
    if (options.store) {
      const records = await options.store.load();
      if (records.length) {
        const result = await pk.add(records);
        pk.rejected = result.rejected;
      }
    }
    return pk;
  }

  private async bind(): Promise<void> {
    const pages = this.context.pages().filter((p: any) => !p.isClosed());
    const page = pages[0] ?? (await this.context.newPage());
    const session: CdpSession = await this.context.newCDPSession(page);
    session.on("Kuromium.passkeyRequest", (p: PasskeyRequest) => this.handlers.request.forEach((h) => h(p)));
    session.on("Kuromium.passkeyPersist", (p: any) => void this.onPersist(p));
    session.on("Kuromium.passkeyRequestEnded", (p: PasskeyRequestEnded) => void this.onEnded(p));
    session.on("Kuromium.passkeyDialogClosed", (p: { requestId: string }) =>
      this.handlers.dialogClosed.forEach((h) => h(p)),
    );
    page.once("close", () => {
      if (this.context.pages().some((p: any) => !p.isClosed())) void this.bind();
    });
    this.session = session;
    this.info = await session.send("Kuromium.passkeyConfigure", this.config);
  }

  private async onPersist(p: { requestId: string; op: "create" | "assert"; record: PasskeyRecord }) {
    let ok = true;
    try {
      if (this.options.store) {
        await this.options.store.save(p.record, p.op);
        if (p.op === "create") this.created.set(p.requestId, p.record.credentialId);
      }
    } catch {
      ok = false;
    }
    await this.session.send("Kuromium.passkeyAck", { requestId: p.requestId, ok });
  }

  private async onEnded(p: PasskeyRequestEnded) {
    const credentialId = this.created.get(p.requestId);
    this.created.delete(p.requestId);
    if (credentialId && p.outcome !== "success") {
      // Saved but never delivered to the site: the site does not know it.
      await this.options.store?.remove?.(credentialId);
    }
    this.handlers.ended.forEach((h) => h(p));
  }

  on(event: "request", handler: Handler<PasskeyRequest>): void;
  on(event: "ended", handler: Handler<PasskeyRequestEnded>): void;
  on(event: "dialogClosed", handler: Handler<{ requestId: string }>): void;
  on(event: "request" | "ended" | "dialogClosed", handler: Handler<any>): void {
    this.handlers[event].push(handler);
  }

  async configure(changes: Omit<PasskeyOptions, "store">): Promise<PasskeyInfo> {
    this.config = { ...this.config, ...changes };
    this.info = await this.session.send("Kuromium.passkeyConfigure", this.config);
    return this.info;
  }

  async approve(requestId: string, credentialId?: string): Promise<void> {
    await this.session.send("Kuromium.passkeyResolve", {
      requestId,
      action: "approve",
      ...(credentialId ? { credentialId } : {}),
    });
  }

  /** Cancels a pending request, or dismisses a dialog left open after its request ended. */
  async cancel(requestId: string): Promise<void> {
    await this.session.send("Kuromium.passkeyResolve", { requestId, action: "cancel" });
  }

  /** The user picks a passkey from the autofill list of a pending conditional get (after clicking the username field). */
  async selectAutofill(credentialId?: string): Promise<string> {
    const r = await this.session.send("Kuromium.passkeySelectAutofill", credentialId ? { credentialId } : {});
    return r.requestId;
  }

  async list(rpId?: string): Promise<PasskeyRecord[]> {
    return (await this.session.send("Kuromium.passkeyList", rpId ? { rpId } : {})).records;
  }

  async add(records: PasskeyRecord[]): Promise<{ added: string[]; rejected: { credentialId: string; reason: string }[] }> {
    return this.session.send("Kuromium.passkeyAdd", { records });
  }

  async remove(credentialIds: string[]): Promise<number> {
    return (await this.session.send("Kuromium.passkeyRemove", { credentialIds })).removed;
  }
}

/** Attach a passkey controller to a Playwright BrowserContext. */
export function attachPasskeys(context: any, options: PasskeyOptions = {}): Promise<Passkeys> {
  return Passkeys.attach(context, options);
}
