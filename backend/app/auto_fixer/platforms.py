"""The platforms SEO Pilot can write fixes for: where their files and menus are.

Order matters: the first platform whose technology was found in the audit is used, so a
CMS wins over the JavaScript library it happens to load.

    tech    technology names from tech_fingerprints.py
    head    how page titles and other <head> tags are written (see platform_guide.py)
    page    file of one page; {path} is "about" or "blog/post", {name} its last part
    layout  file with the shared <html> and <head>
    static  folder for robots.txt, sitemap.xml and llms.txt ("" = website's main folder)
    menu    where to paste values in the platform's own editor, per topic
    auto    topics the platform takes care of by itself
"""

SEO_PLUGINS = {
    "Yoast SEO": {
        "seo": "Pages (or Posts) > open the page > Yoast SEO box > SEO title and Meta description > Update",
        "canonical": "Open the page > Yoast SEO box > Advanced > Canonical URL",
        "noindex": "Open the page > Yoast SEO box > Advanced > Allow search engines to show this content",
        "social": "Open the page > Yoast SEO box > Social tab",
        "robots": "Yoast SEO > Tools > File editor",
        "sitemap": "Yoast SEO > Settings > XML sitemaps > switch on. Your sitemap is then at /sitemap_index.xml",
        "filters": {"title": "wpseo_title", "description": "wpseo_metadesc", "canonical": "wpseo_canonical"},
    },
    "Rank Math": {
        "seo": "Pages (or Posts) > open the page > Rank Math > Edit Snippet > Title and Description > Update",
        "canonical": "Open the page > Rank Math > Advanced tab > Canonical URL",
        "noindex": "Open the page > Rank Math > Advanced tab > Robots Meta",
        "social": "Open the page > Rank Math > Social tab",
        "robots": "Rank Math > General Settings > Edit robots.txt",
        "sitemap": "Rank Math > Dashboard > switch on Sitemap. Your sitemap is then at /sitemap_index.xml",
        "redirect": "Rank Math > Redirections > Add New (switch on the Redirections module first)",
        "filters": {"title": "rank_math/frontend/title", "description": "rank_math/frontend/description",
                    "canonical": "rank_math/frontend/canonical"},
    },
    "All in One SEO": {
        "seo": "Pages (or Posts) > open the page > AIOSEO Settings > Post Title and Meta Description > Update",
        "canonical": "Open the page > AIOSEO Settings > Advanced > Canonical URL",
        "noindex": "Open the page > AIOSEO Settings > Advanced > Robots Setting",
        "social": "Open the page > AIOSEO Settings > Social tab",
        "robots": "All in One SEO > Tools > Robots.txt Editor",
        "sitemap": "All in One SEO > Sitemaps > switch on. Your sitemap is then at /sitemap.xml",
        "filters": {"title": "aioseo_title", "description": "aioseo_description", "canonical": "aioseo_canonical_url"},
    },
    "SEOPress": {
        "seo": "Pages (or Posts) > open the page > SEOPress box > Titles settings > Update",
        "canonical": "Open the page > SEOPress box > Advanced tab > Canonical URL",
        "noindex": "Open the page > SEOPress box > Advanced tab",
        "social": "Open the page > SEOPress box > Social tab",
        "sitemap": "SEO > XML / HTML Sitemap > switch on",
        "filters": {"title": "seopress_titles_title", "description": "seopress_titles_desc"},
    },
    "The SEO Framework": {
        "seo": "Pages (or Posts) > open the page > SEO Settings box > General tab > Update",
        "canonical": "Open the page > SEO Settings box > Visibility tab > Canonical URL",
        "noindex": "Open the page > SEO Settings box > Visibility tab",
        "social": "Open the page > SEO Settings box > Social tab",
        "filters": {},
    },
}

_HOSTED_AUTO = ("sitemap", "speed", "https")


def _hosted(name, tech=None, **menu):
    """A website builder: no source files, everything goes through its editor."""
    return {
        "name": name, "group": "Website builders and shops", "tech": [tech or name], "head": None, "auto": _HOSTED_AUTO,
        "menu": {
            "seo": f"{name} editor > open the page's settings > SEO section",
            "content": f"{name} editor > open the page > click the text, heading or link",
            "image": f"{name} editor > open the page > click the image > image settings > Alt text",
            **menu,
        },
    }


def _js(name, tech, head, page, layout, static="public", **extra):
    return {"name": name, "group": "JavaScript frameworks", "tech": [tech], "head": head, "page": page,
            "layout": layout, "static": static, "menu": {}, "auto": (), **extra}


def _server(name, tech, head, page, layout, static, **extra):
    return {"name": name, "group": "Back-end frameworks and custom code", "tech": tech, "head": head, "page": page,
            "layout": layout, "static": static, "menu": {}, "auto": (), **extra}


def _cms(name, tech, page, layout, menu, **extra):
    return {"name": name, "group": "CMS", "tech": tech, "head": "html", "page": page, "layout": layout,
            "static": "", "menu": menu, "auto": (), **extra}


PLATFORMS = {
    # ---------------- CMS with source files ----------------
    "wordpress": _cms("WordPress", ["WordPress", "WooCommerce", "Easy Digital Downloads"],
                      "Page editor > three-dot menu > Code editor", "wp-content/themes/YOUR-CHILD-THEME/functions.php", {
        "seo": "First install one free SEO plugin (Yoast SEO or Rank Math): WordPress has no field for this. Then open the page and use the plugin's box",
        "canonical": "Install one free SEO plugin (Yoast SEO or Rank Math), open the page and use its Advanced tab",
        "noindex": "Settings > Reading > untick \"Discourage search engines\". For one page, use your SEO plugin's Advanced tab",
        "social": "Install one free SEO plugin (Yoast SEO or Rank Math), open the page and use its Social tab",
        "head": "Install the free WPCode plugin > Code Snippets > Header & Footer > Header box",
        "schema": "Install the free WPCode plugin > Code Snippets > Header & Footer > Header box",
        "content": "Pages (or Posts) > open the page > click the text, heading or link > edit > Update",
        "image": "Open the page > click the image > Alternative text in the right sidebar > Update",
        "lang": "Settings > General > Site Language",
        "robots": "Install one free SEO plugin and use its robots.txt editor",
        "sitemap": "WordPress makes one at /wp-sitemap.xml. If it does not open, check Settings > Reading > \"Discourage search engines\" is unticked",
        "redirect": "Install the free Redirection plugin > Tools > Redirection > Add new",
        "speed": "Install one caching plugin, such as LiteSpeed Cache or W3 Total Cache, and switch on browser cache and compression",
        "https": "Install the certificate at your host, then change both addresses in Settings > General to https://",
    }, head_style="wordpress"),
    "joomla": _cms("Joomla", ["Joomla"], "Content > Articles > open the article > Toggle Editor", "templates/YOUR-TEMPLATE/index.php", {
        "seo": "Menus > open the menu item > Page Display (Browser Page Title) and Metadata (Meta Description) > Save",
        "noindex": "Open the article or menu item > Publishing or Metadata > Robots",
        "content": "Content > Articles > open the article > edit the text > Save",
        "image": "Content > Articles > open the article > click the image > Image description (alt) > Save",
        "head": "System > Site Templates > your template > index.php, inside <head>",
        "schema": "System > Site Templates > your template > index.php, inside <head>",
        "redirect": "Components > Redirects > New",
        "speed": "System > Global Configuration > System tab (cache) and Server tab (Gzip)",
        "https": "System > Global Configuration > Server > Force HTTPS > Entire Site",
    }),
    "drupal": _cms("Drupal", ["Drupal"], "Content > Edit the page > Source button", "themes/custom/YOUR-THEME/templates/html.html.twig", {
        "seo": "Install the Metatag module > edit the page > Meta tags > Basic tags",
        "canonical": "Metatag module > edit the page > Meta tags > Advanced > Canonical URL",
        "noindex": "Metatag module > edit the page > Meta tags > Advanced > Robots",
        "social": "Metatag: Open Graph and Twitter Cards modules > edit the page > Meta tags",
        "content": "Content > Edit the page > change the text > Save",
        "image": "Content > Edit the page > click the image > Alternative text > Save",
        "redirect": "Install the Redirect module > Configuration > Search and metadata > URL redirects",
        "sitemap": "Install the Simple XML Sitemap module > Configuration > Search and metadata",
        "speed": "Configuration > Development > Performance",
    }),
    "magento": _cms("Magento / Adobe Commerce", ["Magento"], "Content > Pages > Edit > Content > Show / Hide Editor",
                    "app/design/frontend/VENDOR/THEME/Magento_Theme/layout/default_head_blocks.xml", {
        "seo": "Content > Pages (or Catalog > Products) > Edit > Search Engine Optimization",
        "canonical": "Stores > Configuration > Catalog > Catalog > Search Engine Optimization > Use Canonical Link Meta Tag",
        "head": "Content > Design > Configuration > Edit > HTML Head > Scripts and Style Sheets",
        "schema": "Content > Design > Configuration > Edit > HTML Head > Scripts and Style Sheets",
        "content": "Content > Pages > Edit > Content",
        "image": "Catalog > Products > Edit > Images And Videos > click the image > Alt Text",
        "robots": "Content > Design > Configuration > Edit > Search Engine Robots",
        "sitemap": "Marketing > SEO & Search > Site Map > Add Sitemap",
        "redirect": "Marketing > SEO & Search > URL Rewrites > Add URL Rewrite",
        "https": "Stores > Configuration > General > Web > Base URLs (Secure)",
    }, head=None),
    "prestashop": _cms("PrestaShop", ["PrestaShop"], "Design > Pages > Edit > Source code", "themes/YOUR-THEME/templates/_partials/head.tpl", {
        "seo": "Shop Parameters > Traffic & SEO > edit the page. Products: Catalog > Products > SEO tab",
        "content": "Design > Pages > Edit",
        "image": "Catalog > Products > open the product > click the image > Caption",
        "robots": "Shop Parameters > Traffic & SEO > Generate robots.txt file",
        "https": "Shop Parameters > General > Enable SSL",
        "speed": "Advanced Parameters > Performance",
    }),
    "opencart": _cms("OpenCart", ["OpenCart"], "Catalog > Information > Edit > Source", "catalog/view/theme/YOUR-THEME/template/common/header.twig", {
        "seo": "Catalog > Products, Categories or Information > Edit > Meta Tag Title and Meta Tag Description",
        "content": "Catalog > Information > Edit > Description",
    }),
    "typo3": _cms("TYPO3", ["TYPO3"], "Page module > open the content element", "Your site package's page template", {
        "seo": "Page module > Edit page properties > SEO tab",
        "canonical": "Edit page properties > SEO tab > Canonical Link",
        "social": "Edit page properties > Social media tab",
        "content": "Page module > open the content element",
        "image": "Open the content element > Images > Alternative Text",
        "redirect": "System > Redirects",
    }),
    "ghost": _cms("Ghost", ["Ghost"], "Open the post > edit the HTML card", "default.hbs in your theme", {
        "seo": "Open the post or page > settings (gear) > Meta data",
        "canonical": "Open the post or page > settings (gear) > Meta data > Canonical URL",
        "social": "Open the post or page > settings (gear) > X card and Facebook card",
        "head": "Settings > Code injection > Site header",
        "schema": "Settings > Code injection > Site header",
        "content": "Open the post or page > edit the text",
        "image": "Open the post > click the image > Alt",
        "redirect": "Settings > Labs > Redirects (upload a redirects file)",
        "lang": "Settings > Publication language",
    }, auto=("sitemap",), static="Your theme's main folder"),

    # ---------------- Website builders and shops ----------------
    "shopify": {
        "name": "Shopify", "group": "Website builders and shops", "tech": ["Shopify"], "head": "liquid",
        "page": "Online Store > Pages > open the page > Show HTML (<>)", "layout": "layout/theme.liquid", "static": None,
        "auto": ("sitemap", "speed", "https", "canonical"),
        "menu": {
            "seo": "Products, Collections or Online Store > Pages > open it > Search engine listing > Edit. Home page: Online Store > Preferences",
            "content": "Online Store > Pages > open the page, or Online Store > Themes > Customize",
            "image": "Products > open the product > click the image > Add alt text. Theme images: Online Store > Themes > Customize",
            "social": "Online Store > Preferences > Social sharing image. The text comes from the search engine listing",
            "lang": "Settings > Languages",
            "redirect": "Content > Menus > URL Redirects > Create URL redirect (older stores: Online Store > Navigation)",
            "robots": "Online Store > Themes > three dots > Edit code > Add a new template > robots.txt",
        },
    },
    "wix": _hosted("Wix", canonical="Wix editor > page settings > SEO basics or Advanced SEO > Additional tags",
                   social="Wix editor > page settings > Social share",
                   seo="Wix editor > Pages > three dots beside the page > SEO basics",
                   noindex="Page settings > SEO basics > Let search engines index this page",
                   schema="Page settings > Advanced SEO > Structured data markup > Add new markup",
                   head="Dashboard > Settings > Custom Code > Add Custom Code > Head (needs a paid plan and your own domain)",
                   robots="Dashboard > Marketing > SEO > Robots.txt Editor",
                   redirect="Dashboard > Marketing > SEO > URL Redirect Manager"),
    "squarespace": _hosted("Squarespace", seo="Pages > gear icon beside the page > SEO",
                           social="Pages > gear icon > Social Image",
                           noindex="Pages > gear icon > SEO > Hide page from search results",
                           head="Pages > Custom Code > Code Injection > Header (needs a plan with code injection)",
                           schema="Pages > Custom Code > Code Injection > Header (needs a plan with code injection)",
                           redirect="Settings > Developer Tools > URL Mappings, one line each: /old -> /new 301"),
    "webflow": _hosted("Webflow", seo="Pages panel > gear icon beside the page > SEO Settings",
                       social="Pages panel > gear icon > Open Graph Settings",
                       canonical="Site settings > SEO > Global Canonical Tag URL",
                       lang="Site settings > General > Language code",
                       head="Pages panel > gear icon > Custom Code > Inside <head> tag (needs a paid plan)",
                       schema="Pages panel > gear icon > Custom Code > Inside <head> tag (needs a paid plan)",
                       robots="Site settings > SEO > Robots.txt",
                       redirect="Site settings > Publishing > 301 redirects (needs a paid plan)"),
    "hubspot": _hosted("HubSpot CMS", seo="Content > Website Pages > Edit > Settings > General (page title, meta description)",
                       canonical="Edit the page > Settings > Advanced > Canonical URL",
                       head="Edit the page > Settings > Advanced > Additional code snippets > Head HTML",
                       schema="Edit the page > Settings > Advanced > Additional code snippets > Head HTML",
                       robots="Settings > Content > Pages > SEO & Crawlers",
                       redirect="Settings > Content > Domains & URLs > URL Redirects"),
    "bigcommerce": _hosted("BigCommerce", seo="Products > open the product > SEO, or Storefront > Web Pages > Advanced Options",
                           head="Storefront > Script Manager > Create a Script > Head",
                           schema="Storefront > Script Manager > Create a Script > Head",
                           robots="Settings > Website > Security & Privacy / Search Engine Robots",
                           redirect="Settings > 301 Redirects"),
    "blogger": _hosted("Blogger", seo="Settings > Meta tags > Enable search description. Then open the post > Search Description",
                       head="Theme > arrow beside Customize > Edit HTML, inside <head>",
                       schema="Theme > arrow beside Customize > Edit HTML, inside <head>",
                       robots="Settings > Crawlers and indexing > Custom robots.txt",
                       redirect="Settings > Errors and redirects > Custom redirects"),
    **{key: _hosted(name) for key, name in (
        ("weebly", "Weebly"), ("godaddy", "GoDaddy Website Builder"), ("hostinger", "Hostinger Website Builder"),
        ("framer", "Framer"), ("carrd", "Carrd"), ("googlesites", "Google Sites"), ("medium", "Medium"), ("ecwid", "Ecwid"),
    )},

    # ---------------- Frameworks that own the page ----------------
    "nextjs": _js("Next.js", "Next.js", "next", "app/{path}/page.jsx", "app/layout.jsx", home="app/page.jsx", jsx=True,
                  note="Using the older pages/ folder? Put the tags inside <Head> from next/head instead."),
    "nuxt": _js("Nuxt", "Nuxt.js", "unhead", "pages/{path}.vue", "nuxt.config.ts", home="pages/index.vue"),
    "gatsby": _js("Gatsby", "Gatsby", "gatsby", "src/pages/{path}.js", "src/html.js", "static", home="src/pages/index.js", jsx=True),
    "remix": _js("Remix", "Remix", "remix", "app/routes/{path}.jsx", "app/root.jsx", home="app/routes/_index.jsx", jsx=True),
    "sveltekit": _js("SvelteKit", "SvelteKit", "svelte", "src/routes/{path}/+page.svelte", "src/app.html", "static", home="src/routes/+page.svelte"),
    "astro": _js("Astro", "Astro", "html", "src/pages/{path}.astro", "src/layouts/Layout.astro", home="src/pages/index.astro"),
    "hugo": _js("Hugo", "Hugo", "frontmatter", "content/{path}.md", "layouts/_default/baseof.html", "static", home="content/_index.md"),
    "jekyll": _js("Jekyll", "Jekyll", "frontmatter", "{path}.md", "_includes/head.html", "", home="index.md"),
    "docusaurus": _js("Docusaurus", "Docusaurus", "frontmatter", "docs/{path}.md", "docusaurus.config.js", "static", home="src/pages/index.js"),
    "laravel": _server("Laravel", ["Laravel"], "blade", "resources/views/{path}.blade.php", "resources/views/layouts/app.blade.php",
                       "public", home="resources/views/welcome.blade.php"),
    "codeigniter": _server("CodeIgniter", ["CodeIgniter"], "html", "app/Views/{path}.php", "app/Views/ (your shared header view)", "public",
                           home="app/Views/home.php", php=True),
    "symfony": _server("Symfony", ["Symfony"], "block", "templates/{path}.html.twig", "templates/base.html.twig", "public", home="templates/index.html.twig"),
    "django": _server("Django", ["Django"], "block", "templates/{path}.html", "templates/base.html", None, home="templates/index.html"),
    "flask": _server("Flask", ["Flask"], "block", "templates/{path}.html", "templates/base.html", None, home="templates/index.html"),
    "rails": _server("Ruby on Rails", ["Ruby on Rails"], "rails", "app/views/{path}.html.erb", "app/views/layouts/application.html.erb", "public",
                     home="app/views/home/index.html.erb"),
    "aspnet": _server("ASP.NET", ["ASP.NET"], "razor", "Pages/{path}.cshtml (or the matching file in Views/)",
                      "Pages/Shared/_Layout.cshtml (or Views/Shared/_Layout.cshtml)", "wwwroot", home="Pages/Index.cshtml (or Views/Home/Index.cshtml)"),
    "spring": _server("Spring (Thymeleaf)", ["Spring"], "html", "src/main/resources/templates/{path}.html",
                      "src/main/resources/templates/ (your shared layout)", "src/main/resources/static", home="src/main/resources/templates/index.html"),
    "angular": _js("Angular", "Angular", "angular", "src/app/{path}/{name}.component.ts", "src/index.html", home="src/app/app.component.ts",
                   template="src/app/{path}/{name}.component.html", spa=True),
    "react": _js("React", "React", "react", "src/pages/ (the component that shows /{path})", "index.html (older projects: public/index.html)",
                 home="src/pages/ (your home page component)", jsx=True, spa=True),
    "vue": _js("Vue.js", "Vue.js", "unhead", "src/views/ (the component that shows /{path})", "index.html", home="src/views/ (your home page component)", spa=True),
    "svelte": _js("Svelte", "Svelte", "svelte", "src/ (the component that shows /{path})", "index.html", home="src/App.svelte", spa=True),
    "express": _server("Express / Node.js", ["Express"], "html", "views/ (the template for /{path})", "views/ (your shared header template)", "public",
                       home="views/index.ejs (or .pug / .hbs)"),

    # ---------------- No framework found ----------------
    "php": _server("Custom PHP website", ["PHP"], "html", "{path}.php", "header.php (or the file with your shared <head>)", "",
                   home="index.php", php=True),
    "html": _server("HTML website", [], "html", "{path}.html", "Each page's .html file", "", home="index.html"),
}

# Used when the audit could not tell and the customer has not chosen.
UNKNOWN = {**PLATFORMS["html"], "name": "Platform not identified", "page": "The file that makes /{path}",
           "home": "The file that makes your home page", "layout": "The file with your shared <head>"}
