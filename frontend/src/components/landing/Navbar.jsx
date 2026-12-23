import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Menu, SearchCheck, X } from "lucide-react";
import { useAuth } from "../../hooks/useAuth";

const NAV_LINKS = [
  { label: "Home", href: "#home" },
  { label: "Features", href: "#features" },
  { label: "How It Works", href: "#how-it-works" },
  { label: "Pricing", href: "#pricing" },
  { label: "About", href: "#about" },
];

export default function Navbar() {
  const { isAuthenticated } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header className={`sp-nav ${scrolled ? "sp-nav--scrolled" : ""}`}>
      <div className="sp-container sp-nav-inner">
        <a href="#home" className="sp-brand" aria-label="SEOPilot Home">
          <span className="sp-brand-icon" aria-hidden="true">
            <SearchCheck size={19} strokeWidth={2.3} />
          </span>
          <span>
            SEO<span className="sp-brand-accent">Pilot</span>
          </span>
        </a>

        <nav className="sp-nav-links" aria-label="Primary navigation">
          {NAV_LINKS.map((link) => (
            <a key={link.href} href={link.href} className="sp-nav-link">
              {link.label}
            </a>
          ))}
        </nav>

        <div className="sp-nav-actions">
          {isAuthenticated ? (
            <Link to="/dashboard" className="sp-btn sp-btn--primary">
              Open Dashboard <ArrowRight size={15} />
            </Link>
          ) : (
            <>
              <Link to="/login" className="sp-btn sp-btn--ghost">
                Sign In
              </Link>
              <Link to="/register" className="sp-btn sp-btn--primary">
                Get Started <ArrowRight size={15} />
              </Link>
            </>
          )}
        </div>

        <button
          type="button"
          className="sp-nav-toggle"
          aria-label={menuOpen ? "Close navigation menu" : "Open navigation menu"}
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((prev) => !prev)}
        >
          {menuOpen ? <X size={20} /> : <Menu size={20} />}
        </button>
      </div>

      <div
        className={`sp-mobile-drawer ${
          menuOpen ? "sp-mobile-drawer--open" : ""
        }`}
      >
        <div className="sp-mobile-links">
          {NAV_LINKS.map((link) => (
            <a
              key={link.href}
              href={link.href}
              onClick={() => setMenuOpen(false)}
            >
              {link.label}
            </a>
          ))}
        </div>
        {isAuthenticated ? (
          <Link
            to="/dashboard"
            className="sp-btn sp-btn--primary"
            style={{ width: "100%" }}
            onClick={() => setMenuOpen(false)}
          >
            Open Dashboard <ArrowRight size={15} />
          </Link>
        ) : (
          <div className="sp-mobile-actions">
            <Link
              to="/login"
              className="sp-btn sp-btn--secondary"
              onClick={() => setMenuOpen(false)}
            >
              Sign In
            </Link>
            <Link
              to="/register"
              className="sp-btn sp-btn--primary"
              onClick={() => setMenuOpen(false)}
            >
              Get Started
            </Link>
          </div>
        )}
      </div>
    </header>
  );
}
