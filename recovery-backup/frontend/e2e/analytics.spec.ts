import { test, expect, type Page } from '@playwright/test'

const stats = (value: number | null) => ({ observed: value === null ? 0 : 1, total: value, average: value, p50: value, p95: value })
async function setup(page: Page, role = 'admin', availability = 'available', fail = false) {
  await page.addInitScript(() => sessionStorage.setItem('companyos_access_token', 'synthetic-ui-test-token'))
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url())
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (url.pathname === '/api/auth/me') return route.fulfill({ json: { id: 'fixture', name: 'Test Admin', role: { name: role }, must_change_password: false, is_active: true } })
    if (url.pathname === '/api/admin/analytics/benchmarks') return route.fulfill({ json: { items: [], total: 0, limit: 100, offset: 0 } })
    if (!url.pathname.startsWith('/api/admin/analytics/')) return route.fulfill({ json: [] })
    expect(route.request().headers().authorization).toBe('Bearer synthetic-ui-test-token')
    if (fail) return route.fulfill({ status: 500, json: { detail: 'SECRET_DATABASE_ERROR' } })
    const base = { availability, start: url.searchParams.get('start'), end: url.searchParams.get('end'), mode: url.searchParams.get('mode'), requests: 3 }
    const endpoint = url.pathname.split('/').pop()
    const payload = endpoint === 'overview' ? { successes: 2, failures: 1, client_errors: 1, server_errors: 0, success_rate: 2/3, latency_ms: stats(120) }
      : endpoint === 'latency' ? { daily: [{ date: '2026-11-20', latency_ms: stats(120) }], stages: [{ stage: 'llm_generation', requests: 1, latency_ms: stats(100) }] }
      : endpoint === 'tokens' ? { generation_invocations: 3, input_tokens: stats(10), output_tokens: stats(0), total_tokens: stats(null), cached_tokens: stats(null), reasoning_tokens: stats(null) }
      : { not_attempted_requests: 2, groups: [{ configuration: { strategy: 'authorized_exact_cosine_v1', top_k: 5, embedding_model: 'synthetic-test-model', dimensions: 768, distance_cutoff: null }, requests: 3, retrieved_chunks: stats(4), supplied_chunks: stats(2) }] }
    await route.fulfill({ json: { ...base, ...payload } })
  })
  await page.goto('/admin/performance')
}

test('renders API metrics, unknown tokens and applies bounded filters', async ({ page }) => {
  await setup(page)
  await expect(page.getByRole('heading', { name: 'Performance Analytics', exact: true })).toBeVisible()
  await expect(page.getByText('66.7%')).toBeVisible()
  await expect(page.getByText(/2 HTTP 2xx\/3xx · 1 HTTP 4xx · 0 HTTP 5xx/)).toBeVisible()
  await expect(page.getByText('2 Company Documents requests have no retrieval attempt or results recorded.')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Performance Analytics' })).toBeVisible()
  await expect(page.getByText('Retrieved: 4 average / 4 P95 chunks (1 observed)')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'total tokens' }).locator('..').getByText('Unknown')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'output tokens' }).locator('..').getByText('0', { exact: true })).toBeVisible()
  await page.getByLabel('Start date (UTC)').fill('2026-11-01')
  await page.getByLabel('End date (UTC, exclusive)').fill('2026-11-08')
  await page.getByLabel('Chat mode').selectOption('grounded')
  const request = page.waitForRequest(r => r.url().includes('/analytics/overview') && r.url().includes('mode=grounded'))
  await page.getByRole('button', { name: 'Apply / refresh' }).click()
  expect(new URL((await request).url()).searchParams.get('start')).toBe('2026-11-01T00:00:00.000Z')
  await page.getByLabel('End date (UTC, exclusive)').fill('2027-01-01')
  await page.getByRole('button', { name: 'Apply / refresh' }).click()
  await expect(page.getByRole('alert')).toHaveText('Choose a range of 1–31 days.')
})

for (const availability of ['disabled', 'unavailable']) test(`handles ${availability}`, async ({ page }) => {
  await setup(page, 'admin', availability)
  await expect(page.getByRole('status').filter({ hasText: availability === 'disabled' ? 'Metrics collection is disabled' : 'Metrics are unavailable' })).toBeVisible()
  await expect(page.getByText('66.7%')).toHaveCount(0)
})

test('safe API error and retry', async ({ page }) => {
  await setup(page, 'admin', 'available', true)
  await expect(page.getByRole('alert')).toContainText('Analytics could not be loaded')
  await expect(page.locator('body')).not.toContainText('SECRET_DATABASE_ERROR')
})

for (const role of ['employee', 'hr']) test(`${role} cannot navigate to analytics`, async ({ page }) => {
  await setup(page, role)
  await expect(page).toHaveURL(/\/chat$/)
  await expect(page.getByRole('link', { name: 'Performance Analytics' })).toHaveCount(0)
})

test('empty metrics have an explicit state', async ({ page }) => {
  await setup(page)
  await page.route('**/api/admin/analytics/**', route => route.fulfill({ json: { availability: 'available', start: '', end: '', mode: null, requests: 0, successes: 0, failures: 0, success_rate: null, latency_ms: stats(null), daily: [], stages: [], generation_invocations: 0, input_tokens: stats(null), output_tokens: stats(null), total_tokens: stats(null), cached_tokens: stats(null), reasoning_tokens: stats(null), groups: [] } }))
  await page.getByRole('button', { name: 'Apply / refresh' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'No metrics recorded' })).toBeVisible()
})

test('dashboard fits a narrow screen', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await setup(page)
  await expect(page.getByRole('heading', { name: 'Provider token usage' })).toBeVisible()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  expect(overflow).toBe(false)
})
