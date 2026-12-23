import { useEffect, useRef, useState } from "react";
import { AuthAlert, AuthSubmit } from "./AuthFields";

const LENGTH = 6;

/**
 * Six-box OTP input: auto-advance, backspace to go back, paste a full code,
 * auto-submit when complete.
 *   onVerify(code)  -> Promise (throw to show the error)
 *   onResend()      -> Promise<{ resend_cooldown_seconds }>
 */
export default function OtpVerify({ email, cooldown = 60, onVerify, onResend }) {
  const [digits, setDigits] = useState(Array(LENGTH).fill(""));
  const [error, setError] = useState("");
  const [errorKey, setErrorKey] = useState(0);
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);
  const [success, setSuccess] = useState(false);
  const [wait, setWait] = useState(cooldown);
  const inputs = useRef([]);

  const code = digits.join("");

  useEffect(() => {
    const t = setTimeout(() => inputs.current[0]?.focus(), 450); // after the flip-in
    return () => clearTimeout(t);
  }, []);

  useEffect(() => {
    if (wait <= 0) return undefined;
    const timer = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);

  const verify = async (value) => {
    if (busy || value.length !== LENGTH) return;
    setError("");
    setBusy(true);
    try {
      await onVerify(value);
      setSuccess(true);
    } catch (err) {
      setError(err.message);
      setErrorKey((k) => k + 1);
      setDigits(Array(LENGTH).fill(""));
      setTimeout(() => inputs.current[0]?.focus(), 0);
      setBusy(false);
    }
  };

  const handleChange = (index, e) => {
    const value = e.target.value.replace(/\D/g, "");
    const next = [...digits];
    if (!value) {
      next[index] = "";
      setDigits(next);
      return;
    }
    let i = index;
    for (const ch of value) {
      if (i >= LENGTH) break;
      next[i++] = ch;
    }
    setDigits(next);
    inputs.current[Math.min(i, LENGTH - 1)]?.focus();
    if (next.every(Boolean)) verify(next.join(""));
  };

  const handleKeyDown = (index, e) => {
    if (e.key === "Backspace" && !digits[index] && index > 0) {
      const next = [...digits];
      next[index - 1] = "";
      setDigits(next);
      inputs.current[index - 1]?.focus();
      e.preventDefault();
    } else if (e.key === "ArrowLeft" && index > 0) {
      inputs.current[index - 1]?.focus();
    } else if (e.key === "ArrowRight" && index < LENGTH - 1) {
      inputs.current[index + 1]?.focus();
    }
  };

  const handlePaste = (e) => {
    const pasted = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, LENGTH);
    if (!pasted) return;
    e.preventDefault();
    const next = Array.from({ length: LENGTH }, (_, i) => pasted[i] || "");
    setDigits(next);
    inputs.current[Math.min(pasted.length, LENGTH - 1)]?.focus();
    if (pasted.length === LENGTH) verify(pasted);
  };

  const resend = async () => {
    setError("");
    try {
      const data = await onResend();
      setInfo(`A new code was sent to ${email}.`);
      setWait(data?.resend_cooldown_seconds || cooldown);
      setDigits(Array(LENGTH).fill(""));
      inputs.current[0]?.focus();
    } catch (err) {
      setError(err.message);
      setErrorKey((k) => k + 1);
    }
  };

  const boxState = success ? "success" : error ? "error" : "";

  return (
    <>
      <div key={errorKey}>{error && <AuthAlert>{error}</AuthAlert>}</div>
      {!error && info && <AuthAlert type="info">{info}</AuthAlert>}

      <form onSubmit={(e) => { e.preventDefault(); verify(code); }}>
        <div className={`ax-otp-boxes ${boxState}`} key={`boxes-${errorKey}`} onPaste={handlePaste}>
          {digits.map((d, i) => (
            <input
              key={i}
              ref={(el) => { inputs.current[i] = el; }}
              className={`ax-otp-box ${d ? "filled" : ""}`}
              style={{ "--i": i }}
              inputMode="numeric"
              autoComplete={i === 0 ? "one-time-code" : "off"}
              maxLength={LENGTH}
              value={d}
              disabled={busy || success}
              aria-label={`Digit ${i + 1}`}
              onChange={(e) => handleChange(i, e)}
              onKeyDown={(e) => handleKeyDown(i, e)}
              onFocus={(e) => e.target.select()}
            />
          ))}
        </div>

        <AuthSubmit
          index={3}
          busy={busy}
          busyText={success ? "Verified!" : "Verifying..."}
          disabled={code.length < LENGTH}
        >
          Verify code
        </AuthSubmit>
      </form>

      <p className="ax-resend ax-in" style={{ "--i": 4 }}>
        Didn't get the code?{" "}
        {wait > 0 ? (
          <span>Resend in <span className="ax-timer">0:{String(wait).padStart(2, "0")}</span></span>
        ) : (
          <button type="button" className="ax-link-btn" onClick={resend}>Resend code</button>
        )}
      </p>
    </>
  );
}
