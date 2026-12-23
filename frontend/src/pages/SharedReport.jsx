import { useEffect } from "react";
import { Link } from "react-router-dom";

import SeoReport from "./SeoReport";

/** Public page behind a share link: one audit, view only, no sign-in. */
export default function SharedReport() {
  useEffect(() => {
    const robots = document.createElement("meta");
    robots.name = "robots";
    robots.content = "noindex, nofollow";
    const referrer = document.createElement("meta");
    referrer.name = "referrer"; // the secret link must not reach other sites
    referrer.content = "no-referrer";
    document.head.append(robots, referrer);
    const title = document.title;
    document.title = "SEO report | SEO Pilot";
    return () => {
      robots.remove();
      referrer.remove();
      document.title = title;
    };
  }, []);

  return (
    <main className="shared-report">
      <SeoReport shared />
      <p className="shared-report-foot">
        Made with <Link to="/">SEO Pilot</Link>
      </p>
    </main>
  );
}
