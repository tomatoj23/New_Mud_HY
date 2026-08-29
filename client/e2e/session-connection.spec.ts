import { randomUUID } from "node:crypto";

import { expect, test, type Page } from "@playwright/test";

import { deliverRegistrationCode } from "./verification-test-support";

const nativeInput = (page: Page, testId: string) =>
  page.getByTestId(testId).locator("input");

async function registerAndLogin(
  page: Page,
  username: string,
  password: string,
): Promise<string> {
  const email = `${username}@example.com`;
  await page.goto("/");
  await nativeInput(page, "email").fill(email);
  await page.getByTestId("request-verification").click();
  await expect(page.getByTestId("verification-hint")).toBeVisible();
  const code = await deliverRegistrationCode(email);
  await nativeInput(page, "verification-code").fill(code);
  await nativeInput(page, "username").fill(username);
  await nativeInput(page, "password").fill(password);
  await page.getByTestId("submit").click();
  await expect(page.getByTestId("announcement")).toContainText("注册成功，请登录");

  await nativeInput(page, "password").fill(password);
  const loginResponse = page.waitForResponse("**/api/v1/auth/login");
  await page.getByTestId("submit").click();
  await expect(page.getByTestId("session-panel")).toBeVisible();
  return ((await (await loginResponse).json()) as { access_token: string }).access_token;
}

test("login opens the runtime connection without persisting the access token", async (
  { page },
  testInfo,
) => {
  const project = testInfo.project.name.replace(/\W/g, "_").slice(0, 10);
  const username = `ws_${project}_${randomUUID().replaceAll("-", "").slice(0, 12)}`;
  const password = "safe-e2e-passphrase-42";

  const accessToken = await registerAndLogin(page, username, password);

  // 连接建立后完成 session.authenticate，H5 只展示脱敏绑定结果。
  await expect(page.getByTestId("connection-state")).toContainText("已连接并完成认证");
  await expect(page.getByTestId("connection-binding")).toContainText("已绑定认证会话");

  const persisted = await page.evaluate(async () => {
    const databases: string[] = [];
    for (const info of await indexedDB.databases()) {
      if (info.name) databases.push(info.name);
    }
    return {
      localStorage: { ...localStorage },
      sessionStorage: { ...sessionStorage },
      indexedDb: databases,
      cookies: document.cookie,
    };
  });

  // access token 只存在于内存 store：任何浏览器持久化面都不含它。
  expect(JSON.stringify(persisted)).not.toContain(accessToken);

  await page.getByTestId("logout").click();
  await expect(page.getByTestId("session-panel")).toHaveCount(0);
});
