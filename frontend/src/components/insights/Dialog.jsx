import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import "../../styles/insights.css";

/** A window over the page. The browser's own <dialog> keeps the focus inside and closes on Escape. */
export default function Dialog({ title, wide = false, onClose, children, footer }) {
  const ref = useRef(null);
  useEffect(() => {
    const box = ref.current;
    if (!box.open) box.showModal();
    return () => box.close();
  }, []);
  return (
    <dialog ref={ref} className={`ins-dialog ${wide ? "is-wide" : ""}`} aria-label={title} onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <header>
        <h3>{title}</h3>
        <button type="button" className="ins-icon" aria-label="Close" onClick={onClose}><X size={18} /></button>
      </header>
      <div className="ins-dialog-body">{children}</div>
      {footer && <footer>{footer}</footer>}
    </dialog>
  );
}
