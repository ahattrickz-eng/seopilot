import { useState } from "react";
import { Check, ClipboardCopy, Code2, Copy, Cpu, FileCode2 } from "lucide-react";

function CopyValue({ text, label = "Copy" }) {
  const [state, setState] = useState("");
  return (
    <button
      type="button"
      className="btn btn-sm btn-success py-0 px-2 d-inline-flex align-items-center gap-1 flex-shrink-0"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setState("Copied");
        } catch {
          setState("Select the text and press Ctrl+C");
        }
        setTimeout(() => setState(""), 2000);
      }}
    >
      {state === "Copied" ? <Check size={13} /> : <Copy size={13} />}
      {state || label}
    </button>
  );
}

function CodeFile({ file }) {
  return (
    <>
      {file.replace && (
        <div className="fix-diff-box before">
          <div className="fix-diff-head">Find this code</div>
          <pre className="fix-diff-code">{file.replace}</pre>
        </div>
      )}
      <div className="fix-diff-box after">
        <div className="fix-diff-head d-flex align-items-center justify-content-between gap-2">
          <span className="platform-file">
            <FileCode2 size={14} /> {file.file || "Code"}
          </span>
          <CopyValue text={file.code} label="Copy code" />
        </div>
        <pre className="fix-diff-code">{file.code}</pre>
      </div>
    </>
  );
}

function Fields({ fields }) {
  const pages = [...new Set(fields.map((f) => f.page))];
  return pages.map((page) => (
    <div key={page || "site"} className="platform-fields">
      {page && <div className="platform-fields-page">{page}</div>}
      {fields
        .filter((f) => f.page === page)
        .map((f, i) => (
          <div key={`${f.label}-${i}`} className="platform-field">
            <div>
              <small>
                {f.label}
                {f.about ? ` · ${f.about}` : ""}
              </small>
              <span>{f.value}</span>
            </div>
            <CopyValue text={f.value} />
          </div>
        ))}
    </div>
  ));
}

/** One fix, written for the website's own technology: edit the source, or copy and paste values. */
export default function PlatformGuide({ guide, platformName }) {
  const [chosen, setChosen] = useState("");
  const methods = [
    ["paste", "Copy and paste", ClipboardCopy],
    ["source", "Source code", Code2],
  ].filter(([id]) => guide?.[id]);
  if (!methods.length) return null;

  const active = guide[chosen] ? chosen : guide.recommended;
  const method = guide[active];

  return (
    <div className="platform-guide">
      <div className="platform-guide-top">
        <strong>How to fix it{platformName ? ` on ${platformName}` : ""}</strong>
        {methods.length > 1 && (
          <div className="btn-group btn-group-sm" role="group" aria-label="Choose how to fix it">
            {methods.map(([id, label, Icon]) => (
              <button
                key={id}
                type="button"
                aria-pressed={active === id}
                className={`btn ${active === id ? "btn-primary" : "btn-outline-secondary"}`}
                onClick={() => setChosen(id)}
              >
                <Icon size={13} /> {label}
                {guide.recommended === id ? " (easiest)" : ""}
              </button>
            ))}
          </div>
        )}
      </div>

      {method.steps?.length > 0 && (
        <ol className="platform-steps">
          {method.steps.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      )}
      {method.fields?.length > 0 && <Fields fields={method.fields} />}
      {method.code && <CodeFile file={{ file: "Code to paste", code: method.code }} />}
      {method.files?.map((file, i) => (
        <CodeFile key={`${file.file}-${i}`} file={file} />
      ))}
    </div>
  );
}

/** Shows which technology the fixes are written for and lets the customer correct it. */
export function PlatformBar({ platform, saving, onChange }) {
  if (!platform) return null;
  const groups = [...new Set(platform.options.map((o) => o.group))];

  let note = "The audit could not tell what your website is built with. Choose it to get the right files and menus.";
  if (platform.chosen) {
    note = platform.detected_name
      ? `You chose this. The audit found ${platform.detected_name}.`
      : "You chose this. The audit could not tell by itself.";
  } else if (platform.detected_id) {
    note = `Found by your latest audit${platform.plugin ? `, with ${platform.plugin}` : ""}. Not right? Choose another.`;
  }

  return (
    <div className="platform-bar">
      <span className="fix-card-icon">
        <Cpu size={18} />
      </span>
      <div className="platform-bar-text">
        <strong>
          Fixes written for: {platform.name}
          {platform.version ? ` (${platform.version})` : ""}
        </strong>
        <small>{note}</small>
      </div>
      <select
        className="form-select form-select-sm"
        aria-label="Technology your website is built with"
        value={platform.chosen ? platform.id : ""}
        disabled={saving}
        onChange={(e) => onChange(e.target.value)}
      >
        <option value="">
          Automatic{platform.detected_name ? `: ${platform.detected_name}` : ""}
        </option>
        {groups.map((group) => (
          <optgroup key={group} label={group}>
            {platform.options
              .filter((o) => o.group === group)
              .map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
          </optgroup>
        ))}
      </select>
    </div>
  );
}
