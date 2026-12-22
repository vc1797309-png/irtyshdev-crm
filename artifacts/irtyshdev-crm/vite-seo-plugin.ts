import type { Plugin } from 'vite';

export function seoFilesPlugin(basePath: string, publicRoutes: string[], privateRoutes: string[]): Plugin {
  const prefix = `/${basePath.split('/').filter(Boolean).join('/')}`.replace(/^\/$/, '');
  const configuredUrl = process.env.PUBLIC_APP_URL || process.env.SITE_URL || '';
  const normalizeBase = (origin: string) => {
    const url = new URL(origin);
    const suffix = prefix;
    const pathname = url.pathname.replace(/\/+$/, '');
    url.pathname = suffix && !pathname.endsWith(suffix) ? `${pathname}${suffix}` : pathname;
    return `${url.origin}${url.pathname.replace(/\/+$/, '')}`;
  };
  const configuredBase = () => configuredUrl ? normalizeBase(configuredUrl) : '';
  const requestBase = (req: { headers: Record<string, string | string[] | undefined> }) => {
    if (configuredUrl) return configuredBase();
    const forwarded = (value: string | string[] | undefined) => (Array.isArray(value) ? value[0] : value)?.split(',')[0]?.trim();
    const host = forwarded(req.headers['x-forwarded-host']) || forwarded(req.headers.host) || 'localhost';
    const protocol = forwarded(req.headers['x-forwarded-proto']) || (host.includes('localhost') ? 'http' : 'https');
    return normalizeBase(`${protocol}://${host}`);
  };
  const xml = (value: string) => value.replace(/[<>&'"]/g, (character) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', "'": '&apos;', '"': '&quot;' })[character] || character);
  const render = (base: string) => {
    const paths = (path: string) => `${prefix}${path === '/' ? '/' : path}` || '/';
    const robots = [
      'User-agent: *',
      `Allow: ${paths('/')}`,
      ...privateRoutes.map((path) => `Disallow: ${paths(path)}`),
      'Disallow: /api/',
      ...(base ? [`Sitemap: ${base}/sitemap.xml`] : []),
      '',
    ].join('\n');
    const entries = base ? publicRoutes.map((path) => `  <url><loc>${xml(`${base}${path === '/' ? '/' : path}`)}</loc><changefreq>weekly</changefreq><priority>${path === '/' ? '1.0' : '0.7'}</priority></url>`).join('\n') : '';
    const sitemap = `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${entries}\n</urlset>`;
    return { robots, sitemap };
  };
  return {
    name: 'irtyshdev-public-seo-files',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const pathname = new URL(req.url || '/', 'http://localhost').pathname;
        const relative = prefix && pathname.startsWith(prefix) ? pathname.slice(prefix.length) || '/' : pathname;
        if (relative !== '/robots.txt' && relative !== '/sitemap.xml') return next();
        const files = render(requestBase(req));
        res.statusCode = 200;
        res.setHeader('Content-Type', relative.endsWith('.xml') ? 'application/xml; charset=utf-8' : 'text/plain; charset=utf-8');
        res.setHeader('Cache-Control', 'public, max-age=3600');
        res.end(relative.endsWith('.xml') ? files.sitemap : files.robots);
      });
    },
    transformIndexHtml: {
      order: 'post',
      handler(html) {
        const base = configuredBase();
        if (!base) return html;
        const absoluteImage = `${base}/og-cover.webp`;
        let output = html.replace(/(<meta property="og:image" content=")[^"]+(")/, `$1${absoluteImage}$2`)
          .replace(/(<meta name="twitter:image" content=")[^"]+(")/, `$1${absoluteImage}$2`);
        output = output.replace('</head>', `<link rel="canonical" href="${base}/" />\n    <meta property="og:url" content="${base}/" />\n    </head>`);
        return output;
      },
    },
    generateBundle() {
      const files = render(configuredBase());
      this.emitFile({ type: 'asset', fileName: 'robots.txt', source: files.robots });
      this.emitFile({ type: 'asset', fileName: 'sitemap.xml', source: files.sitemap });
    },
  };
}
