export default function EmptyState({ title = "Nothing here yet", description = "Add a website and run an SEO audit to get started." }) {
  return <div className="empty-state"><div className="empty-icon">✦</div><strong>{title}</strong><p>{description}</p></div>;
}
