import { useState } from "react";
import { Check, Copy, Wand2 } from "lucide-react";

import { patchCode } from "../services/fixService";

const SHARED = "shared";
const MAX_CODE = 300000;

/** Real pixel size of an image, or null when it does not load within 8 seconds. */
function measure(address) {
  return new Promise((resolve) => {
    const image = new Image();
    const finish = (size) => {
      clearTimeout(timer);
      resolve(size);
    };
    const timer = setTimeout(() => finish(null), 8000);
    image.onload = () =>
      finish(image.naturalWidth && image.naturalHeight ? [image.naturalWidth, image.naturalHeight] : null);
    image.onerror = () => finish(null);
    image.src = address;
  });
}

/** Paste a page's own code and get it back with this fix in it. */
export default function CodeFixer({ fix, lastCode, onFixed }) {
  const { file, pages } = fix.paste_target;
  const [page, setPage] = useState(pages[0] || "");
  const [code, setCode] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  const place = file || page;
  const earlier = lastCode[place];
  const shared = page === SHARED;

  const change = (setter) => (value) => {
    setter(value);
    setResult(null);
    setError("");
  };
  const changeCode = change(setCode);
  const changePage = change(setPage);

  const run = async () => {
    if (code.length > MAX_CODE) {
      setError("This code is too long. Paste only the file with the problem (up to 300,000 characters).");
      return;
    }
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const request = { code, page: file ? "" : page };
      let data = await patchCode(fix.id, request);
      if (data.measure?.length) {
        const sizes = await Promise.all(data.measure.map(measure));
        const known = Object.fromEntries(data.measure.map((a, i) => [a, sizes[i]]).filter(([, size]) => size));
        if (Object.keys(known).length) data = await patchCode(fix.id, { ...request, sizes: known });
      }
      setResult(data);
      if (data.changes.length) onFixed(place, data.code);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(result.code);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Your browser blocked copying. Select the code and press Ctrl+C.");
    }
  };

  const fixed = result?.changes.length > 0;
  const label = file ? `Your ${file} code` : "Your page's code";
  // What is still in the text, so the note goes away once it is filled in
  const open = (result?.brackets || []).filter((text) => result.code.includes(text));

  return (
    <section className="code-fixer" aria-label={`Fix your own code: ${fix.issue_title}`}>
      <div className="code-fixer-head">
        <strong>Paste your code and get it back fixed</strong>
        <small>
          {file
            ? `Paste your whole ${file} file. Leave the box empty if you do not have one yet.`
            : "Paste the whole file of the page. Only this issue is changed."}{" "}
          Your code is not saved.
        </small>
      </div>

      {!file && (
        <div className="code-fixer-row">
          <select
            className="form-select form-select-sm"
            aria-label="Which page is this code from?"
            value={page}
            disabled={busy}
            onChange={(e) => changePage(e.target.value)}
          >
            {pages.map((url) => (
              <option key={url} value={url}>
                {url}
              </option>
            ))}
            <option value={SHARED}>Shared header file (used by every page)</option>
          </select>
        </div>
      )}

      <textarea
        className="form-control"
        rows={6}
        spellCheck={false}
        aria-label={label}
        placeholder={file ? `Paste your ${file} here` : shared ? "Paste your header file here, for example header.php" : "Paste this page's code here"}
        value={code}
        disabled={busy}
        onChange={(e) => changeCode(e.target.value)}
      />

      <div className="code-fixer-row">
        <button type="button" className="btn btn-sm btn-primary" disabled={busy || (!file && !code.trim())} onClick={run}>
          <Wand2 size={14} /> {busy ? "Fixing..." : "Fix my code"}
        </button>
        {earlier && earlier !== code && !result && (
          <button type="button" className="btn btn-sm btn-outline-secondary" disabled={busy} onClick={() => changeCode(earlier)}>
            Use the code from my last fix
          </button>
        )}
        {code && (
          <button type="button" className="btn btn-sm btn-outline-secondary" disabled={busy} onClick={() => changeCode("")}>
            Clear
          </button>
        )}
      </div>

      {error && (
        <div className="alert alert-warning" role="alert">
          {error}
        </div>
      )}

      {result && (
        <div role="status" className="d-grid gap-2" style={{ minWidth: 0 }}>
          {fixed && (
            <ul>
              {result.changes.slice(0, 15).map((item, i) => (
                <li key={i}>
                  <strong>Line {item.line}:</strong> {item.text}
                </li>
              ))}
              {result.changes.length > 15 && <li>and {result.changes.length - 15} more changes</li>}
            </ul>
          )}
          {result.notes.map((note) => (
            <div key={note} className="alert alert-info">
              {note}
            </div>
          ))}
          {result.found.length > 0 && (
            <ul>
              {result.found.map((item) => (
                <li key={item.line}>
                  <strong>Line {item.line}:</strong> <code>{item.text}</code>
                </li>
              ))}
            </ul>
          )}
          {open.length > 0 && (
            <div className="alert alert-warning">
              Fill in these texts in the code below before you copy it: {open.join(", ")}
            </div>
          )}
        </div>
      )}

      {fixed && (
        <>
          <div className="code-fixer-row justify-content-between">
            <strong>Your fixed code</strong>
            <button type="button" className="btn btn-sm btn-success" onClick={copy}>
              {copied ? <Check size={13} /> : <Copy size={13} />} {copied ? "Copied" : "Copy all"}
            </button>
          </div>
          <textarea
            className="form-control"
            rows={12}
            spellCheck={false}
            aria-label="Your fixed code"
            value={result.code}
            onChange={(e) => {
              setResult({ ...result, code: e.target.value });
              onFixed(place, e.target.value);
            }}
          />
        </>
      )}
    </section>
  );
}
