export default function ScoreCard({ score = 0, grade = "Not analysed" }) {
  const safe = Math.max(0, Math.min(100, Number(score) || 0));
  return <div className="score-card"><div className="score-ring" style={{"--score": `${safe * 3.6}deg`}}><div><strong>{safe}</strong><span>/ 100</span></div></div><div><span className="eyebrow">OVERALL SEO SCORE</span><h4>{grade}</h4><p className="muted mb-0">Based on the latest available audit.</p></div></div>;
}
