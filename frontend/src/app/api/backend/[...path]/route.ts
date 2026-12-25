import { NextRequest, NextResponse } from 'next/server';

export const dynamic = 'force-dynamic';
// Allow up to 60s on Vercel Hobby when upstream free-tier backend wakes from sleep
export const maxDuration = 60;

type RouteContext = {
  params: Promise<{ path: string[] }>;
};

const ALLOWED_ROUTES: Record<string, ReadonlySet<string>> = {
  GET: new Set(['health', 'ohlcv', 'symbols/search']),
  POST: new Set(['search/symbol']),
};

const RESTRICTED_PATHS = new Set([
  'search',
  'api/keys',
  'index',
  'health',
  'ohlcv',
  'symbols/search',
  'search/symbol',
]);

function extractShowcaseClientIp(request: NextRequest): string | null {
  const realIp = request.headers.get('x-real-ip')?.trim();
  if (realIp) {
    return realIp;
  }

  const forwardedFor = request.headers.get('x-forwarded-for');
  if (forwardedFor) {
    const entries = forwardedFor
      .split(',')
      .map((entry) => entry.trim())
      .filter(Boolean);
    if (entries.length > 0) {
      return entries[entries.length - 1];
    }
  }

  return null;
}

async function handleProxy(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { path } = await context.params;
  const segments = Array.isArray(path) ? path : [];

  if (segments.length === 0 || segments.some((seg) => !seg || seg === '.' || seg === '..')) {
    return NextResponse.json({ detail: 'Not found' }, { status: 404 });
  }

  const joinedPath = segments.join('/');
  const method = request.method.toUpperCase();
  const allowedForMethod = ALLOWED_ROUTES[method];

  if (!allowedForMethod || !allowedForMethod.has(joinedPath)) {
    const status = RESTRICTED_PATHS.has(joinedPath) ? 403 : 404;
    const detail =
      status === 403
        ? 'Endpoint is not permitted via the public showcase proxy'
        : 'Not found';
    return NextResponse.json({ detail }, { status });
  }

  const showcaseApiKey = process.env.FINSEARCH_SHOWCASE_API_KEY?.trim();
  if (!showcaseApiKey) {
    return NextResponse.json(
      { detail: 'Showcase API key is not configured on the server' },
      { status: 503 },
    );
  }

  const apiUrl = (process.env.API_URL || 'http://localhost:8000').replace(/\/+$/, '');
  const targetUrl = `${apiUrl}/${joinedPath}${request.nextUrl.search}`;

  const upstreamHeaders = new Headers();
  upstreamHeaders.set('X-API-Key', showcaseApiKey);

  const clientIp = extractShowcaseClientIp(request);
  if (clientIp) {
    upstreamHeaders.set('X-Showcase-Client-IP', clientIp);
  }

  const init: RequestInit = {
    method,
    headers: upstreamHeaders,
    cache: 'no-store',
  };

  if (method === 'POST') {
    upstreamHeaders.set('Content-Type', 'application/json');
    const rawBody = await request.text();
    init.body = rawBody;
  }

  let upstreamResponse: Response;
  try {
    upstreamResponse = await fetch(targetUrl, init);
  } catch {
    return NextResponse.json(
      { detail: 'Unable to reach pattern search backend' },
      { status: 503 },
    );
  }

  const responseHeaders = new Headers();
  for (const headerName of ['x-ratelimit-limit', 'x-ratelimit-remaining', 'retry-after']) {
    const value = upstreamResponse.headers.get(headerName);
    if (value !== null) {
      responseHeaders.set(headerName, value);
    }
  }

  const rawText = await upstreamResponse.text();
  if (!rawText) {
    return new NextResponse(null, {
      status: upstreamResponse.status,
      headers: responseHeaders,
    });
  }

  try {
    const jsonBody: unknown = JSON.parse(rawText);
    return NextResponse.json(jsonBody, {
      status: upstreamResponse.status,
      headers: responseHeaders,
    });
  } catch {
    const contentType = upstreamResponse.headers.get('content-type') || 'text/plain; charset=utf-8';
    responseHeaders.set('content-type', contentType);
    return new NextResponse(rawText, {
      status: upstreamResponse.status,
      headers: responseHeaders,
    });
  }
}

export async function GET(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  return handleProxy(request, context);
}

export async function POST(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  return handleProxy(request, context);
}

export async function PUT(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  return handleProxy(request, context);
}

export async function PATCH(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  return handleProxy(request, context);
}

export async function DELETE(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  return handleProxy(request, context);
}
