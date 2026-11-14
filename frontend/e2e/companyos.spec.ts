import { expect, test, type Page } from '@playwright/test'

const employeeEmail = 'e2e.employee@example.com'
const changedPassword = 'E2E-Employee-Changed-2026!'
const annualLeaveQuestion = 'Explain the annual leave policy.'

async function signIn(page: Page, email: string, password: string) {
  await page.goto('/login')
  await page.getByLabel('Work email').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

async function readEmployeeAuthorization(page: Page) {
  return page.evaluate(async ({ hrDocument, privateDocument }) => {
    const token = sessionStorage.getItem('companyos_access_token')
    const headers = { Authorization: `Bearer ${token}` }
    const [adminOverview, userList, createUser, documents, hrSource, privateSource] = await Promise.all([
      fetch('/api/admin/overview', { headers }),
      fetch('/api/admin/users', { headers }),
      fetch('/api/admin/users', {
        method: 'POST',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: 'Must Not Be Created',
          email: 'must-not-be-created@example.com',
          role: 'admin',
        }),
      }),
      fetch('/api/documents', { headers }),
      fetch(`/api/documents/${hrDocument.id}/versions/${hrDocument.version}/chunks/${hrDocument.chunk}`, { headers }),
      fetch(`/api/documents/${privateDocument.id}/versions/${privateDocument.version}/chunks/${privateDocument.chunk}`, { headers }),
    ])
    return {
      adminOverview: adminOverview.status,
      userList: userList.status,
      createUser: createUser.status,
      documents: (await documents.json()) as Array<{ title: string }>,
      hrSource: hrSource.status,
      privateSource: privateSource.status,
    }
  }, {
    hrDocument: parseDocumentFixture(process.env.E2E_HR_DOCUMENT!),
    privateDocument: parseDocumentFixture(process.env.E2E_PRIVATE_DOCUMENT!),
  })
}

function parseDocumentFixture(value: string): { id: string; version: string; chunk: string } {
  const [id, version, chunk] = value.split(':')
  if (!id || !version || !chunk) throw new Error('Invalid seeded document fixture.')
  return { id, version, chunk }
}

test('admin provisions an employee who changes password, chats, reloads history, and opens a citation', async ({ page }) => {
  await signIn(
    page,
    process.env.E2E_ADMIN_EMAIL!,
    process.env.E2E_ADMIN_PASSWORD!,
  )
  await expect(page.getByRole('heading', { name: 'How can I help you today?' })).toBeVisible()
  const adminRoleCreationStatus = await page.evaluate(async () => {
    const token = sessionStorage.getItem('companyos_access_token')
    const response = await fetch('/api/admin/users', {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        name: 'Must Not Become Admin',
        email: 'must-not-become-admin@example.com',
        role: 'admin',
      }),
    })
    return response.status
  })
  expect(adminRoleCreationStatus).toBe(422)
  await page.getByRole('link', { name: 'Administration' }).click()
  await page.getByRole('button', { name: 'Create account' }).click()

  const createDialog = page.locator('.admin-account-dialog')
  await createDialog.getByLabel('Name').fill('E2E Employee')
  await createDialog.getByLabel('Email').fill(employeeEmail)
  await createDialog.getByLabel('Role').selectOption('employee')
  await createDialog.getByRole('button', { name: 'Create account' }).click()

  const temporaryPassword = await page.locator('.temporary-password code').textContent()
  expect(temporaryPassword).toBeTruthy()
  await page.getByRole('button', { name: 'Done' }).click()
  await page.getByRole('button', { name: 'Log out' }).click()

  await signIn(page, employeeEmail, temporaryPassword!)
  await expect(page.getByRole('heading', { name: 'Choose your permanent password' })).toBeVisible()
  await page.getByLabel('Temporary password').fill(temporaryPassword!)
  await page.getByLabel('New password', { exact: true }).fill(changedPassword)
  await page.getByLabel('Confirm new password').fill(changedPassword)
  await page.getByRole('button', { name: 'Change password' }).click()
  await expect(page.getByRole('heading', { name: 'How can I help you today?' })).toBeVisible()

  const employeeAuthorization = await readEmployeeAuthorization(page)
  expect(employeeAuthorization.adminOverview).toBe(403)
  expect(employeeAuthorization.userList).toBe(403)
  expect(employeeAuthorization.createUser).toBe(403)
  expect(employeeAuthorization.hrSource).toBe(404)
  expect(employeeAuthorization.privateSource).toBe(404)
  expect(employeeAuthorization.documents.map((document) => document.title)).toContain(
    'E2E Company Leave Policy',
  )
  expect(employeeAuthorization.documents.map((document) => document.title)).not.toContain(
    'E2E HR Compensation Guide',
  )
  expect(employeeAuthorization.documents.map((document) => document.title)).not.toContain(
    'E2E Private Admin Notes',
  )

  await page.getByLabel('Message CompanyOS AI').fill(annualLeaveQuestion)
  await page.getByRole('button', { name: 'Send message' }).click()
  await expect(page.getByText(`E2E general response: ${annualLeaveQuestion}`)).toBeVisible()

  await page.reload()
  const savedConversation = page.getByRole('button', { name: annualLeaveQuestion })
  await expect(savedConversation).toBeVisible()
  await savedConversation.click()
  await expect(page.getByText(`E2E general response: ${annualLeaveQuestion}`)).toBeVisible()

  await page.getByRole('button', { name: 'Company Documents' }).click()
  await page.getByLabel('Message CompanyOS AI').fill('How much annual leave do employees receive?')
  await page.getByRole('button', { name: 'Send message' }).click()
  await expect(
    page.getByText(/E2E grounded response: Employees receive 18 days of annual leave/),
  ).toBeVisible()

  await page.getByRole('button', { name: /E2E Company Leave Policy/ }).click()
  const sourceDialog = page.getByRole('dialog', { name: 'Source excerpt' })
  await expect(sourceDialog.locator('h2')).toHaveText('E2E Company Leave Policy')
  await expect(sourceDialog.locator('.source-excerpt')).toContainText(
    'Employees receive 18 days of annual leave',
  )
})

test('HR can see HR documents but not private documents and is denied admin APIs', async ({ page }) => {
  await signIn(page, process.env.E2E_HR_EMAIL!, process.env.E2E_HR_PASSWORD!)
  await expect(page.getByRole('heading', { name: 'How can I help you today?' })).toBeVisible()

  const authorization = await page.evaluate(async () => {
    const token = sessionStorage.getItem('companyos_access_token')
    const headers = { Authorization: `Bearer ${token}` }
    const [overview, users, createUser, documents, conversations] = await Promise.all([
      fetch('/api/admin/overview', { headers }),
      fetch('/api/admin/users', { headers }),
      fetch('/api/admin/users', {
        method: 'POST',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: 'Must Not Be Created',
          email: 'hr-must-not-create@example.com',
          role: 'employee',
        }),
      }),
      fetch('/api/documents', { headers }),
      fetch('/api/chat/conversations', { headers }),
    ])
    return {
      overviewStatus: overview.status,
      usersStatus: users.status,
      createUserStatus: createUser.status,
      conversationCount: (await conversations.json()).length as number,
      documents: (await documents.json()) as Array<{ title: string }>,
    }
  })

  expect(authorization.overviewStatus).toBe(403)
  expect(authorization.usersStatus).toBe(403)
  expect(authorization.createUserStatus).toBe(403)
  expect(authorization.conversationCount).toBe(0)
  expect(authorization.documents.map((document) => document.title)).toContain(
    'E2E HR Compensation Guide',
  )
  expect(authorization.documents.map((document) => document.title)).not.toContain(
    'E2E Private Admin Notes',
  )
})
