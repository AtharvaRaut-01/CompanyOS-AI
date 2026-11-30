import { test, expect, type Page } from '@playwright/test'

const run = (id: string, strategy: string) => ({ id, strategy, timestamp: '2026-11-21T08:46:08Z', corpus_sizes: [1000,10000,100000], artifact_version: 1, fingerprint: id })
async function setup(page: Page, kind: 'empty' | 'baseline' | 'compare' | 'error') {
  await page.addInitScript(() => sessionStorage.setItem('companyos_access_token', 'synthetic-browser-token'))
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url())
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (url.pathname === '/api/auth/me') return route.fulfill({ json: { id: 'fixture', name: 'Admin', role: { name: 'admin' }, must_change_password: false, is_active: true } })
    if (url.pathname === '/api/admin/analytics/benchmarks') {
      if (kind === 'error') return route.fulfill({ status: 503, json: { detail: 'PRIVATE_ERROR' } })
      const items = kind === 'empty' ? [] : kind === 'baseline' ? [run('a','exact_vector')] : [run('a','exact_vector'), run('b','optimized')]
      return route.fulfill({ json: { items, total: items.length, limit: 100, offset: 0 } })
    }
    if (url.pathname === '/api/admin/analytics/benchmarks/compare') {
      const observations = [
        { corpus_size: 1000, role: 'employee', metrics: { mean_ms: { baseline: 10, comparison: 5, improvement_percent: 50 }, p50_ms: { baseline: 10, comparison: 20, improvement_percent: -100 }, p95_ms: { baseline: 12, comparison: 6, improvement_percent: 50 } } },
        { corpus_size: 10000, role: 'hr', metrics: { mean_ms: { baseline: 30, comparison: 15, improvement_percent: 50 }, p50_ms: { baseline: 20, comparison: 10, improvement_percent: 50 }, p95_ms: { baseline: 40, comparison: 20, improvement_percent: 50 } } },
      ].filter(item => item.role === url.searchParams.get('role') && String(item.corpus_size) === url.searchParams.get('corpus_size'))
      return route.fulfill({ json: {
      status: 'compatible', missing_metadata: [], mismatched_metadata: [], observations: [
        ...observations,
      ] } })
    }
    const base = { availability: 'available', start: '', end: '', mode: null, requests: 0 }
    const stat = { observed: 0, total: null, average: null, p95: null }
    const endpoint = url.pathname.split('/').pop()
    return route.fulfill({ json: { ...base, successes: 0, failures: 0, success_rate: null, latency_ms: stat,
      daily: [], stages: [], groups: [], generation_invocations: 0, input_tokens: stat, output_tokens: stat, total_tokens: stat, cached_tokens: stat, reasoning_tokens: stat,
      endpoint } })
  })
  await page.goto('/admin/performance')
}

test('empty and baseline-only states', async ({ page }) => {
  await setup(page, 'empty')
  await expect(page.getByText('No benchmark runs imported.')).toBeVisible()
  await page.reload()
})

test('baseline without optimized run', async ({ page }) => {
  await setup(page, 'baseline')
  await expect(page.getByText('No optimized benchmark is available yet.')).toBeVisible()
})

test('selectors, filters and measured changes', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await setup(page, 'compare')
  await page.getByLabel('Comparison run').selectOption('b')
  await expect(page.getByText('+50%').first()).toBeVisible()
  await expect(page.getByText('-100%')).toBeVisible()
  const filteredRequest = page.waitForRequest(request => request.url().includes('/benchmarks/compare') && request.url().includes('role=hr') && request.url().includes('corpus_size=10000'))
  await page.getByLabel('Corpus size').selectOption('10000')
  await page.getByLabel('Role').selectOption('hr')
  await filteredRequest
  await expect(page.getByText('30', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false)
})

test('safe load error', async ({ page }) => {
  await setup(page, 'error')
  await expect(page.getByText('Benchmark storage is unavailable.')).toBeVisible()
  await expect(page.locator('body')).not.toContainText('PRIVATE_ERROR')
})
