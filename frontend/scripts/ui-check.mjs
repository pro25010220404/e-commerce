import { chromium } from 'playwright'

const base = process.env.BASE_URL || 'http://127.0.0.1:5173'
const errors = []

const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
page.on('console', (msg) => {
  if (msg.type() === 'error') errors.push(`console: ${msg.text()}`)
})
page.on('pageerror', (err) => errors.push(`pageerror: ${err.message}`))

await page.goto(`${base}/login`, { waitUntil: 'networkidle' })
await page.fill('#username', 'admin')
await page.fill('#password', 'yanxuan2026')
await page.getByRole('button', { name: /登录/ }).click()
await page.waitForURL(`${base}/`)

await page.goto(`${base}/workbench`, { waitUntil: 'networkidle' })
await page.getByRole('button', { name: '生成脚本', exact: true }).click()
await page.waitForSelector('.script-card')
await page.waitForTimeout(600)
const count = await page.locator('.script-card').count()
console.log('script cards:', count)
await page.screenshot({ path: '../docs/ui-workbench.png', fullPage: false })

await page.locator('.script-card').first().getByRole('button', { name: /采纳/ }).click()
await page.waitForSelector('.toast')
console.log('toast:', await page.locator('.toast').innerText())

await page.goto(`${base}/insights`, { waitUntil: 'networkidle' })
await page.getByRole('button', { name: /运行 AI 洞察/ }).click()
await page.waitForTimeout(900)
const insightCards = await page.locator('.tag-red').count()
console.log('insight red tags:', insightCards)
await page.screenshot({ path: '../docs/ui-insights.png', fullPage: false })

await page.goto(`${base}/live-console`, { waitUntil: 'networkidle' })
await page.waitForTimeout(700)
console.log('live console:', await page.locator('.hero-title h1').innerText())
await page.waitForSelector('.timeline li.current')
console.log('current segment:', await page.locator('.now-panel h2').innerText())
await page.screenshot({ path: '../docs/ui-live-console.png', fullPage: false })

await page.goto(`${base}/live`, { waitUntil: 'networkidle' })
await page.getByRole('button', { name: /重新切片/ }).click()
await page.waitForTimeout(900)
const clips = await page.locator('text=SCORE').count()
console.log('clip score tags:', clips)
await page.screenshot({ path: '../docs/ui-live.png', fullPage: false })

console.log('errors:', errors.length ? errors : 'none')
await browser.close()
