import { useEffect, useRef, useState } from "react";
import { Printer } from "lucide-react";
import Dialog from "../insights/Dialog";

/** Shows an invoice. Printing it offers "Save as PDF" in every browser. */
export default function InvoiceDialog({ id, load, onClose }) {
  const frame = useRef(null);
  const [page, setPage] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    load(id).then((p) => active && setPage(p)).catch((e) => active && setError(e.message));
    return () => { active = false; };
  }, [id, load]);

  const print = () => {
    const title = document.title;
    document.title = `${page.title} ${page.number.replaceAll("/", "-")}`; // becomes the name of the PDF
    frame.current.contentWindow.focus();
    frame.current.contentWindow.print();
    document.title = title;
  };

  return (
    <Dialog title={page ? `${page.title} ${page.number}` : "Invoice"} wide onClose={onClose}
      footer={
        <button type="button" className="btn btn-primary" disabled={!page} onClick={print}>
          <Printer size={15} /> Print or save as PDF
        </button>
      }>
      {error && <div className="alert alert-danger mb-0">{error}</div>}
      {!page && !error && <p className="text-muted mb-0">Loading invoice...</p>}
      {/* No scripts can run in here */}
      {page && <iframe ref={frame} title={page.title} srcDoc={page.html} sandbox="allow-same-origin allow-modals"
        style={{ width: "100%", height: "56vh", border: 0, display: "block" }} />}
    </Dialog>
  );
}
