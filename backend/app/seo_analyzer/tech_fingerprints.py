"""Technology fingerprints (SEO Pilot's own list, Wappalyzer-compatible rule format).

Each entry:
    cats      list of category ids (see CATEGORIES)
    html      regex(es) matched against the page HTML
    scriptSrc regex(es) matched against <script src> URLs
    headers   {header-name: regex} ("" = header only has to exist)
    cookies   {cookie-name: ""}  (names only; values are never stored)
    meta      {meta-name: regex}  (e.g. generator)
    url       regex matched against the page address
    implies   other technologies this one implies
    autofix   how SEO Pilot can apply fixes on this platform

Version capture: append "\\;version:\\1" to a regex to read group 1 as the version.
"""

CATEGORIES = {
    1: "CMS",
    2: "E-commerce",
    3: "Page builder",
    4: "JavaScript framework",
    5: "Web framework",
    6: "Programming language",
    7: "Web server",
    8: "CDN",
    9: "Hosting / PaaS",
    10: "Analytics",
    11: "Tag manager",
    12: "SEO plugin",
    13: "JavaScript library",
    14: "UI framework",
    15: "Font scripts",
    16: "Marketing automation",
    17: "Live chat",
    18: "Security",
    19: "Caching / performance",
    20: "Static site generator",
    21: "Payment",
    22: "Advertising",
    23: "Maps",
    24: "Reverse proxy",
    25: "Website builder",
    26: "Forms",
    27: "Video",
    28: "Database",
}

# How SEO Pilot can apply fixes, keyed by platform
AUTOFIX = {
    "wordpress": "Full auto-fix via SEO Pilot WordPress plugin / REST API",
    "shopify": "Auto-fix via Shopify Admin API (planned)",
    "api_partial": "Partial: only the SEO fields the platform API allows",
    "code_access": "Paste the ready-made code into your site files (FTP or your hosting file manager)",
    "manual": "Copy the ready-made code and steps into your website editor",
}

TECHNOLOGIES = {
    # ---------------- CMS ----------------
    "WordPress": {
        "cats": [1], "autofix": "wordpress",
        "html": [r"/wp-content/", r"/wp-includes/", r"<link[^>]+wp-json"],
        "scriptSrc": [r"/wp-includes/js/", r"wp-emoji-release\.min\.js"],
        "meta": {"generator": r"^WordPress ?([\d.]+)?\;version:\1"},
        "headers": {"link": r"rel=\"https://api\.w\.org/\"", "x-pingback": r"/xmlrpc\.php"},
        "implies": ["PHP", "MySQL"],
    },
    "Joomla": {
        "cats": [1], "autofix": "code_access",
        "meta": {"generator": r"Joomla!?\s*([\d.]+)?\;version:\1"},
        "html": [r"/media/jui/", r"/components/com_"],
        "implies": ["PHP"],
    },
    "Drupal": {
        "cats": [1], "autofix": "code_access",
        "meta": {"generator": r"^Drupal(?:\s([\d.]+))?\;version:\1"},
        "headers": {"x-drupal-cache": "", "x-generator": r"^Drupal(?:\s([\d.]+))?\;version:\1"},
        "html": [r"/sites/default/files/", r"drupal-settings-json"],
        "implies": ["PHP"],
    },
    "Ghost": {"cats": [1], "autofix": "api_partial", "meta": {"generator": r"^Ghost(?:\s([\d.]+))?\;version:\1"}, "headers": {"x-ghost-cache-status": ""}, "implies": ["Node.js"]},
    "Contentful": {"cats": [1], "autofix": "api_partial", "html": [r"images\.ctfassets\.net"]},
    "Strapi": {"cats": [1], "autofix": "code_access", "headers": {"x-powered-by": r"^Strapi"}},
    "Sanity": {"cats": [1], "autofix": "code_access", "html": [r"cdn\.sanity\.io"]},
    "TYPO3": {"cats": [1], "autofix": "code_access", "meta": {"generator": r"TYPO3\s*(?:CMS\s*)?([\d.]+)?\;version:\1"}, "html": [r"/typo3conf/", r"/typo3temp/"], "implies": ["PHP"]},
    "HubSpot CMS": {"cats": [1], "autofix": "api_partial", "html": [r"hs-sites\.com", r"/hubfs/"], "meta": {"generator": r"HubSpot"}},
    "Blogger": {"cats": [1], "autofix": "manual", "meta": {"generator": r"^Blogger$"}, "html": [r"\.blogspot\.com"]},
    "Medium": {"cats": [1], "autofix": "manual", "html": [r"cdn-client\.medium\.com"]},

    # ---------------- E-commerce ----------------
    "Shopify": {
        "cats": [2], "autofix": "shopify",
        "html": [r"cdn\.shopify\.com", r"Shopify\.theme", r"myshopify\.com"],
        "headers": {"x-shopid": "", "x-shopify-stage": "", "powered-by": r"Shopify"},
        "cookies": {"_shopify_y": "", "_shopify_s": ""},
    },
    "WooCommerce": {
        "cats": [2], "autofix": "wordpress",
        "html": [r"/wp-content/plugins/woocommerce/", r"woocommerce-"],
        "meta": {"generator": r"WooCommerce ?([\d.]+)?\;version:\1"},
        "cookies": {"woocommerce_cart_hash": "", "woocommerce_items_in_cart": ""},
        "implies": ["WordPress"],
    },
    "Magento": {"cats": [2], "autofix": "code_access", "html": [r"Mage\.Cookies", r"/static/version\d+/frontend/", r"mage/cookies"], "cookies": {"frontend": "", "X-Magento-Vary": ""}, "headers": {"x-magento-cache-debug": ""}, "implies": ["PHP"]},
    "PrestaShop": {"cats": [2], "autofix": "code_access", "meta": {"generator": r"PrestaShop"}, "html": [r"var prestashop ="], "implies": ["PHP"]},
    "OpenCart": {"cats": [2], "autofix": "code_access", "html": [r"index\.php\?route=(?:common|product)/"], "cookies": {"OCSESSID": ""}, "implies": ["PHP"]},
    "BigCommerce": {"cats": [2], "autofix": "api_partial", "html": [r"cdn\d+\.bigcommerce\.com"], "headers": {"x-bc-storefront": ""}},
    "Squarespace Commerce": {"cats": [2], "autofix": "api_partial", "html": [r"squarespace-commerce"]},
    "Ecwid": {"cats": [2], "autofix": "api_partial", "scriptSrc": [r"app\.ecwid\.com"]},
    "Easy Digital Downloads": {"cats": [2], "autofix": "wordpress", "html": [r"/wp-content/plugins/easy-digital-downloads/"], "implies": ["WordPress"]},

    # ---------------- Website builders ----------------
    "Wix": {"cats": [25], "autofix": "api_partial", "html": [r"static\.wixstatic\.com", r"wix-warmup-data"], "meta": {"generator": r"Wix\.com"}, "headers": {"x-wix-request-id": ""}},
    "Squarespace": {"cats": [25], "autofix": "api_partial", "html": [r"static1\.squarespace\.com", r"Static\.SQUARESPACE_CONTEXT"], "headers": {"server": r"Squarespace"}},
    "Webflow": {"cats": [25], "autofix": "api_partial", "html": [r"data-wf-page=", r"assets\.website-files\.com", r"uploads-ssl\.webflow\.com"], "meta": {"generator": r"Webflow"}},
    "Weebly": {"cats": [25], "autofix": "manual", "html": [r"editmysite\.com"], "scriptSrc": [r"weebly\.com"]},
    "GoDaddy Website Builder": {"cats": [25], "autofix": "manual", "meta": {"generator": r"Go Daddy Website Builder|Starfield Technologies"}, "html": [r"img1\.wsimg\.com"]},
    "Framer": {"cats": [25], "autofix": "manual", "html": [r"framerusercontent\.com", r"__framer_"], "meta": {"generator": r"Framer"}},
    "Carrd": {"cats": [25], "autofix": "manual", "html": [r"carrd\.co"]},
    "Google Sites": {"cats": [25], "autofix": "manual", "html": [r"gstatic\.com/atari/"], "meta": {"generator": r"Google Sites"}},
    "Hostinger Website Builder": {"cats": [25], "autofix": "manual", "html": [r"zyrosite\.com", r"userapp\.zyrosite"]},

    # ---------------- Page builders (WordPress) ----------------
    "Elementor": {"cats": [3], "autofix": "wordpress", "html": [r"/wp-content/plugins/elementor/", r"elementor-kit-"], "meta": {"generator": r"Elementor ([\d.]+)\;version:\1"}, "implies": ["WordPress"]},
    "Divi": {"cats": [3], "autofix": "wordpress", "html": [r"/wp-content/themes/Divi/", r"et_pb_section"], "implies": ["WordPress"]},
    "WPBakery": {"cats": [3], "autofix": "wordpress", "html": [r"js_composer", r"vc_row"], "meta": {"generator": r"WPBakery"}, "implies": ["WordPress"]},
    "Beaver Builder": {"cats": [3], "autofix": "wordpress", "html": [r"/wp-content/plugins/bb-plugin/", r"fl-builder-content"], "implies": ["WordPress"]},
    "Oxygen": {"cats": [3], "autofix": "wordpress", "html": [r"/wp-content/plugins/oxygen/", r"(?<![\w-])ct-section(?![\w-])"], "implies": ["WordPress"]},
    "Bricks": {"cats": [3], "autofix": "wordpress", "html": [r"/wp-content/themes/bricks/", r"brxe-"], "implies": ["WordPress"]},
    "Gutenberg": {"cats": [3], "autofix": "wordpress", "html": [r"wp-block-library", r"class=\"wp-block-"], "implies": ["WordPress"]},
    "Astra": {"cats": [3], "autofix": "wordpress", "html": [r"/wp-content/themes/astra/"], "implies": ["WordPress"]},
    "GeneratePress": {"cats": [3], "autofix": "wordpress", "html": [r"/wp-content/themes/generatepress/"], "implies": ["WordPress"]},

    # ---------------- SEO plugins ----------------
    "Yoast SEO": {"cats": [12], "autofix": "wordpress", "html": [r"<!-- This site is optimized with the Yoast SEO(?: Premium)? plugin v([\d.]+)\;version:\1", r"yoast-schema-graph"], "implies": ["WordPress"]},
    "Rank Math": {"cats": [12], "autofix": "wordpress", "html": [r"<!-- Search Engine Optimization by Rank Math", r"rank-math-schema"], "implies": ["WordPress"]},
    "All in One SEO": {"cats": [12], "autofix": "wordpress", "html": [r"<!-- All in One SEO(?: Pro)? ([\d.]+)\;version:\1", r"aioseo-"], "implies": ["WordPress"]},
    "SEOPress": {"cats": [12], "autofix": "wordpress", "html": [r"/wp-content/plugins/wp-seopress/"], "implies": ["WordPress"]},
    "The SEO Framework": {"cats": [12], "autofix": "wordpress", "html": [r"<!-- The SEO Framework by Sybre Waaijer"], "implies": ["WordPress"]},

    # ---------------- Caching / performance ----------------
    "WP Rocket": {"cats": [19], "autofix": "wordpress", "html": [r"<!-- This website is like a Rocket", r"/wp-content/cache/wp-rocket/"], "headers": {"x-rocket-nginx-serving-static": ""}, "implies": ["WordPress"]},
    "LiteSpeed Cache": {"cats": [19], "autofix": "wordpress", "html": [r"<!-- Page (?:optimized|cached) by LiteSpeed Cache"], "headers": {"x-litespeed-cache": ""}},
    "W3 Total Cache": {"cats": [19], "autofix": "wordpress", "html": [r"<!--\s*Performance optimized by W3 Total Cache"], "implies": ["WordPress"]},
    "WP Super Cache": {"cats": [19], "autofix": "wordpress", "html": [r"<!-- Dynamic page generated in [\d.]+ seconds\. -->\s*<!-- Cached page generated by WP-Super-Cache"], "implies": ["WordPress"]},
    "Autoptimize": {"cats": [19], "autofix": "wordpress", "html": [r"/wp-content/cache/autoptimize/"], "implies": ["WordPress"]},
    "NitroPack": {"cats": [19], "autofix": "manual", "html": [r"nitro-lazy", r"cdn-nitropack"]},
    "Varnish": {"cats": [19], "headers": {"via": r"varnish", "x-varnish": ""}},

    # ---------------- JavaScript frameworks ----------------
    "React": {"cats": [4], "autofix": "code_access", "html": [r"data-reactroot", r"data-reactid", r"react-dom"], "scriptSrc": [r"react(?:-dom)?(?:\.production)?(?:\.min)?\.js"]},
    "Next.js": {"cats": [4, 5], "autofix": "code_access", "html": [r"/_next/static/", r"id=\"__next\"", r"__NEXT_DATA__"], "headers": {"x-powered-by": r"^Next\.js ?([\d.]+)?\;version:\1"}, "implies": ["React", "Node.js"]},
    "Vue.js": {"cats": [4], "autofix": "code_access", "html": [r"data-v-[0-9a-f]{8}", r"data-server-rendered"], "scriptSrc": [r"vue(?:\.runtime)?(?:\.global)?(?:\.prod)?(?:\.min)?\.js"]},
    "Nuxt.js": {"cats": [4, 5], "autofix": "code_access", "html": [r"id=\"__nuxt\"", r"window\.__NUXT__", r"/_nuxt/"], "implies": ["Vue.js", "Node.js"]},
    "Angular": {"cats": [4], "autofix": "code_access", "html": [r"ng-version=\"([\d.]+)\"\;version:\1", r"<app-root"]},
    "AngularJS": {"cats": [4], "autofix": "code_access", "html": [r"ng-app=", r"ng-controller="], "scriptSrc": [r"angular(?:\.min)?\.js"]},
    "Svelte": {"cats": [4], "autofix": "code_access", "html": [r"class=\"[^\"]*svelte-[a-z0-9]+"]},
    "SvelteKit": {"cats": [4, 5], "autofix": "code_access", "html": [r"/_app/immutable/", r"data-sveltekit"], "implies": ["Svelte", "Node.js"]},
    "Gatsby": {"cats": [20], "autofix": "code_access", "html": [r"id=\"___gatsby\""], "meta": {"generator": r"^Gatsby(?: ([\d.]+))?\;version:\1"}, "implies": ["React"]},
    "Astro": {"cats": [20], "autofix": "code_access", "html": [r"astro-island", r"data-astro-cid"], "meta": {"generator": r"^Astro v?([\d.]+)\;version:\1"}},
    "Remix": {"cats": [4, 5], "autofix": "code_access", "html": [r"__remixContext"], "implies": ["React"]},
    "Ember.js": {"cats": [4], "autofix": "code_access", "html": [r"id=\"ember\d+\"", r"ember-application"]},
    "Alpine.js": {"cats": [13], "html": [r"x-data=\"", r"\bx-show="], "scriptSrc": [r"alpinejs"]},
    "htmx": {"cats": [13], "html": [r"\bhx-(?:get|post|target|swap)="], "scriptSrc": [r"htmx(?:\.min)?\.js"]},
    "Hugo": {"cats": [20], "autofix": "code_access", "meta": {"generator": r"^Hugo ([\d.]+)\;version:\1"}},
    "Jekyll": {"cats": [20], "autofix": "code_access", "meta": {"generator": r"^Jekyll v?([\d.]+)\;version:\1"}, "html": [r"<!-- Begin Jekyll SEO tag"]},
    "Docusaurus": {"cats": [20], "autofix": "code_access", "meta": {"generator": r"^Docusaurus(?: v?([\d.]+))?\;version:\1"}, "implies": ["React"]},

    # ---------------- Back-end frameworks & languages ----------------
    "Laravel": {"cats": [5], "autofix": "code_access", "cookies": {"laravel_session": "", "XSRF-TOKEN": ""}, "implies": ["PHP"]},
    "CodeIgniter": {"cats": [5], "autofix": "code_access", "cookies": {"ci_session": ""}, "implies": ["PHP"]},
    "Symfony": {"cats": [5], "autofix": "code_access", "headers": {"x-debug-token": ""}, "implies": ["PHP"]},
    "Django": {"cats": [5], "autofix": "code_access", "cookies": {"django_language": "", "csrftoken": ""}, "html": [r"csrfmiddlewaretoken"], "implies": ["Python"]},
    "Flask": {"cats": [5], "autofix": "code_access", "headers": {"server": r"Werkzeug/?([\d.]+)?\;version:\1"}, "implies": ["Python"]},
    "Ruby on Rails": {"cats": [5], "autofix": "code_access", "html": [r"csrf-param\" content=\"authenticity_token\""], "headers": {"x-powered-by": r"Phusion Passenger"}, "cookies": {"_rails_session": ""}, "implies": ["Ruby"]},
    "ASP.NET": {"cats": [5], "autofix": "code_access", "headers": {"x-aspnet-version": r"([\d.]+)\;version:\1", "x-powered-by": r"^ASP\.NET"}, "html": [r"__VIEWSTATE"], "cookies": {"ASP.NET_SessionId": "", "ASPSESSIONID": ""}, "implies": ["Microsoft .NET"]},
    "Express": {"cats": [5], "autofix": "code_access", "headers": {"x-powered-by": r"^Express$"}, "implies": ["Node.js"]},
    "Spring": {"cats": [5], "autofix": "code_access", "headers": {"x-application-context": ""}, "implies": ["Java"]},
    "PHP": {"cats": [6], "headers": {"x-powered-by": r"^PHP/?([\d.]+)?\;version:\1", "server": r"PHP/?([\d.]+)?\;version:\1"}, "cookies": {"PHPSESSID": ""}, "url": r"\.php(?:[?#]|$)"},
    "Python": {"cats": [6], "headers": {"server": r"(?:^|\s)Python/?([\d.]+)?\;version:\1"}},
    "Node.js": {"cats": [6]},
    "Ruby": {"cats": [6]},
    "Java": {"cats": [6], "cookies": {"JSESSIONID": ""}},
    "Microsoft .NET": {"cats": [6]},
    "MySQL": {"cats": [28]},

    # ---------------- Web servers & proxies ----------------
    "Nginx": {"cats": [7, 24], "headers": {"server": r"nginx(?:/([\d.]+))?\;version:\1"}},
    "Apache": {"cats": [7], "headers": {"server": r"Apache(?:/([\d.]+))?\;version:\1"}},
    "LiteSpeed": {"cats": [7], "headers": {"server": r"^LiteSpeed"}},
    "Microsoft IIS": {"cats": [7], "headers": {"server": r"^Microsoft-IIS(?:/([\d.]+))?\;version:\1"}},
    "OpenResty": {"cats": [7], "headers": {"server": r"openresty(?:/([\d.]+))?\;version:\1"}, "implies": ["Nginx"]},
    "Caddy": {"cats": [7], "headers": {"server": r"^Caddy"}},
    "Envoy": {"cats": [24], "headers": {"server": r"^envoy", "x-envoy-upstream-service-time": ""}},

    # ---------------- CDN / hosting ----------------
    "Cloudflare": {"cats": [8, 18], "headers": {"cf-ray": "", "server": r"^cloudflare"}, "cookies": {"__cf_bm": "", "__cfruid": ""}},
    "cdnjs": {"cats": [8], "html": [r"cdnjs\.cloudflare\.com"]},
    "Amazon CloudFront": {"cats": [8], "headers": {"x-amz-cf-id": "", "via": r"CloudFront"}},
    "Fastly": {"cats": [8], "headers": {"x-fastly-request-id": "", "fastly-debug-digest": ""}},
    "Akamai": {"cats": [8], "headers": {"x-akamai-transformed": "", "server": r"AkamaiGHost"}},
    "BunnyCDN": {"cats": [8], "headers": {"server": r"^BunnyCDN", "cdn-requestid": ""}},
    "jsDelivr": {"cats": [8], "scriptSrc": [r"cdn\.jsdelivr\.net"]},
    "unpkg": {"cats": [8], "scriptSrc": [r"unpkg\.com"]},
    "Vercel": {"cats": [9], "headers": {"x-vercel-id": "", "server": r"^Vercel"}},
    "Netlify": {"cats": [9], "headers": {"x-nf-request-id": "", "server": r"^Netlify"}},
    "GitHub Pages": {"cats": [9], "headers": {"server": r"^GitHub\.com"}},
    "Heroku": {"cats": [9], "headers": {"via": r"[\d.-]+ vegur"}},
    "Amazon S3": {"cats": [9], "headers": {"server": r"^AmazonS3"}},
    "Google Cloud": {"cats": [9], "headers": {"via": r"1\.1 google", "server": r"^Google Frontend"}},
    "Firebase Hosting": {"cats": [9], "html": [r"/__/firebase/"]},
    "Hostinger": {"cats": [9], "headers": {"platform": r"hostinger", "panel": r"hpanel"}},
    "WP Engine": {"cats": [9], "headers": {"x-powered-by": r"WP Engine", "wpe-backend": ""}},
    "Kinsta": {"cats": [9], "headers": {"x-kinsta-cache": ""}},
    "SiteGround": {"cats": [9], "headers": {"host-header": r"6b7412fb82ca5edfd0917e3957f05d89", "x-sg-id": ""}},

    # ---------------- Analytics & tags ----------------
    "Google Analytics 4": {"cats": [10], "scriptSrc": [r"googletagmanager\.com/gtag/js\?id=G-"], "html": [r"gtag\(['\"]config['\"],\s*['\"]G-"]},
    "Google Analytics (Universal)": {"cats": [10], "scriptSrc": [r"google-analytics\.com/(?:analytics|ga)\.js"], "html": [r"['\"]UA-\d{4,}-\d+['\"]"]},
    "Google Tag Manager": {"cats": [11], "html": [r"googletagmanager\.com/gtm\.js", r"googletagmanager\.com/ns\.html\?id=GTM-"], "scriptSrc": [r"googletagmanager\.com/gtm\.js"]},
    "Microsoft Clarity": {"cats": [10], "html": [r"clarity\.ms/tag/"]},
    "Hotjar": {"cats": [10], "html": [r"static\.hotjar\.com", r"hjSiteSettings"]},
    "Matomo": {"cats": [10], "html": [r"matomo\.js", r"piwik\.js", r"_paq\.push"]},
    "Plausible": {"cats": [10], "scriptSrc": [r"plausible\.io/js/"]},
    "Mixpanel": {"cats": [10], "html": [r"cdn\.mxpnl\.com", r"mixpanel\.init"]},
    "Segment": {"cats": [10], "html": [r"cdn\.segment\.com/analytics\.js"]},
    "Meta Pixel": {"cats": [22], "html": [r"connect\.facebook\.net/[\w_]+/fbevents\.js", r"fbq\(['\"]init"]},
    "LinkedIn Insight Tag": {"cats": [22], "html": [r"snap\.licdn\.com/li\.lms-analytics"]},
    "Google Ads": {"cats": [22], "html": [r"googleadservices\.com/pagead/conversion", r"gtag\(['\"]config['\"],\s*['\"]AW-"]},
    "Google AdSense": {"cats": [22], "html": [r"pagead2\.googlesyndication\.com"]},
    "TikTok Pixel": {"cats": [22], "html": [r"analytics\.tiktok\.com"]},

    # ---------------- Marketing / chat / forms ----------------
    "HubSpot": {"cats": [16], "html": [r"js\.hs-scripts\.com", r"js\.hsforms\.net"]},
    "Mailchimp": {"cats": [16], "html": [r"chimpstatic\.com", r"list-manage\.com"]},
    "Klaviyo": {"cats": [16], "html": [r"static\.klaviyo\.com"]},
    "Intercom": {"cats": [17], "html": [r"widget\.intercom\.io", r"intercomSettings"]},
    "Tawk.to": {"cats": [17], "html": [r"embed\.tawk\.to"]},
    "Crisp": {"cats": [17], "html": [r"client\.crisp\.chat"]},
    "Zendesk": {"cats": [17], "html": [r"static\.zdassets\.com"]},
    "Drift": {"cats": [17], "html": [r"js\.driftt\.com"]},
    "WhatsApp chat button": {"cats": [17], "html": [r"(?:api\.whatsapp\.com/send|wa\.me/\d)"]},
    "Contact Form 7": {"cats": [26], "html": [r"/wp-content/plugins/contact-form-7/", r"wpcf7"], "implies": ["WordPress"]},
    "Gravity Forms": {"cats": [26], "html": [r"/wp-content/plugins/gravityforms/", r"gform_wrapper"], "implies": ["WordPress"]},
    "WPForms": {"cats": [26], "html": [r"/wp-content/plugins/wpforms"], "implies": ["WordPress"]},
    "Typeform": {"cats": [26], "html": [r"embed\.typeform\.com"]},
    "Google reCAPTCHA": {"cats": [18], "html": [r"google\.com/recaptcha/", r"g-recaptcha"]},
    "hCaptcha": {"cats": [18], "html": [r"hcaptcha\.com/1/api\.js"]},
    "Wordfence": {"cats": [18], "html": [r"/wp-content/plugins/wordfence/"], "implies": ["WordPress"]},

    # ---------------- Libraries / UI / fonts / media ----------------
    "jQuery": {"cats": [13], "scriptSrc": [r"jquery(?:-([\d.]+))?(?:\.min)?\.js(?:\?ver=([\d.]+))?\;version:\1\2"], "html": [r"/jquery(?:\.min)?\.js"]},
    "jQuery UI": {"cats": [13], "scriptSrc": [r"jquery-ui(?:\.min)?\.js"]},
    "Lodash": {"cats": [13], "scriptSrc": [r"lodash(?:\.min)?\.js"]},
    "GSAP": {"cats": [13], "scriptSrc": [r"gsap(?:\.min)?\.js", r"TweenMax"]},
    "Swiper": {"cats": [13], "html": [r"swiper-wrapper", r"swiper-bundle"]},
    "Slick": {"cats": [13], "html": [r"slick-slider", r"slick\.min\.js"]},
    "Lottie": {"cats": [13], "html": [r"lottie(?:-player|\.min\.js|-web)"]},
    "Bootstrap": {"cats": [14], "html": [r"bootstrap(?:\.bundle)?(?:\.min)?\.(?:css|js)(?:\?ver=([\d.]+))?\;version:\1"]},
    "Tailwind CSS": {"cats": [14], "html": [r"tailwindcss", r"class=\"[^\"]*\b(?:sm|md|lg):(?:flex|grid|hidden|block)\b"]},
    "Bulma": {"cats": [14], "html": [r"bulma(?:\.min)?\.css"]},
    "Foundation": {"cats": [14], "html": [r"foundation(?:\.min)?\.css"]},
    "Font Awesome": {"cats": [15], "html": [r"font-?awesome", r"kit\.fontawesome\.com"]},
    "Google Fonts": {"cats": [15], "html": [r"fonts\.googleapis\.com", r"fonts\.gstatic\.com"]},
    "Adobe Fonts": {"cats": [15], "html": [r"use\.typekit\.net"]},
    "YouTube embed": {"cats": [27], "html": [r"youtube(?:-nocookie)?\.com/embed/"]},
    "Vimeo": {"cats": [27], "html": [r"player\.vimeo\.com"]},
    "Google Maps": {"cats": [23], "html": [r"maps\.googleapis\.com/maps/api/js", r"google\.com/maps/embed"]},
    "Stripe": {"cats": [21], "html": [r"js\.stripe\.com"]},
    "Razorpay": {"cats": [21], "html": [r"checkout\.razorpay\.com"]},
    "PayPal": {"cats": [21], "html": [r"paypal\.com/sdk/js", r"paypalobjects\.com"]},
}
