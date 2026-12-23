export default function Loading({ label = "Loading..." }) {
  return <div className="loading-state"><div className="spinner-border spinner-border-sm text-primary" role="status"/><span>{label}</span></div>;
}
