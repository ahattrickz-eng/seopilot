import { Info, Quote } from "lucide-react";

const SAMPLE_TESTIMONIALS = [
  {
    initials: "SF",
    quote:
      "“Having an automated crawl score alongside grouped issue summaries lets our small product team spot missing meta tags and heading problems in minutes instead of spending an afternoon in spreadsheets.”",
    name: "Sample Persona — SaaS Founder",
    role: "Illustrative use case · Early-stage web product",
  },
  {
    initials: "TM",
    quote:
      "“The AI recommendations translate technical HTML findings into clear next steps our content and engineering teammates can actually agree on—and nothing goes live without our explicit approval.”",
    name: "Sample Persona — Technical Marketer",
    role: "Illustrative use case · Growth & content operations",
  },
  {
    initials: "FD",
    quote:
      "“Keeping multiple client domains in one dashboard with stored SEO report history makes it straightforward to verify whether our fixes improved the site score after each deployment.”",
    name: "Sample Persona — Freelance Developer",
    role: "Illustrative use case · Multi-site maintenance",
  },
];

export default function Testimonials() {
  return (
    <section className="sp-section">
      <div className="sp-container">
        <div className="sp-section-header">
          <span className="sp-eyebrow">Built for Modern Web Teams</span>
          <h2>How Teams Use SEOPilot</h2>
          <p>
            Explore representative feedback scenarios illustrating how founders,
            marketers, and developers streamline SEO audits.
          </p>
          <div style={{ marginTop: 16 }}>
            <span className="sp-demo-tag">
              <Info size={13} /> Sample placeholder testimonials — illustrative
              scenarios, not verified customer reviews
            </span>
          </div>
        </div>

        <div className="sp-testimonials-grid">
          {SAMPLE_TESTIMONIALS.map((item) => (
            <article className="sp-testimonial-card" key={item.name}>
              <div>
                <Quote size={26} color="#93C5FD" />
                <p className="sp-testimonial-quote">{item.quote}</p>
              </div>

              <div className="sp-testimonial-author">
                <div className="sp-avatar" aria-hidden="true">
                  {item.initials}
                </div>
                <div>
                  <strong>{item.name}</strong>
                  <span>{item.role}</span>
                </div>
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
