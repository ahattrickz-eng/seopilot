import React from "react";
import Navbar from "../components/landing/Navbar";
import Hero from "../components/landing/Hero";
import TrustedBy from "../components/landing/TrustedBy";
import Features from "../components/landing/Features";
import HowItWorks from "../components/landing/HowItWorks";
import DashboardPreview from "../components/landing/DashboardPreview";
import Benefits from "../components/landing/Benefits";
import Testimonials from "../components/landing/Testimonials";
import Pricing from "../components/landing/Pricing";
import FAQ from "../components/landing/FAQ";
import CTA from "../components/landing/CTA";
import Footer from "../components/landing/Footer";
import "../styles/landing.css";

class LandingErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="sp-landing-root" style={{ padding: "80px 24px", textAlign: "center" }}>
          <h2>Unable to display page content</h2>
          <p style={{ color: "#475569", marginBottom: 20 }}>
            Please refresh the page to try again.
          </p>
          <button
            type="button"
            className="sp-btn sp-btn--primary"
            onClick={() => window.location.reload()}
          >
            Reload Page
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

export default function Landing() {
  return (
    <LandingErrorBoundary>
      <div className="sp-landing-root">
        <Navbar />
        <main>
          <Hero />
          <TrustedBy />
          <Features />
          <HowItWorks />
          <DashboardPreview />
          <Benefits />
          <Testimonials />
          <Pricing />
          <FAQ />
          <CTA />
        </main>
        <Footer />
      </div>
    </LandingErrorBoundary>
  );
}
