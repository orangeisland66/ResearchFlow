import { expect, test } from "@playwright/test";

test("chat mode switches the prompt and submitted action", async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem("rf-token", "test"));
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/chat/stream")) {
      expect(route.request().postDataJSON().action).toBe("import_paper");
      await route.fulfill({
        contentType: "text/event-stream",
        body: 'event: token\ndata: {"text":"导入完成"}\n\nevent: done\ndata: {}\n\n',
      });
      return;
    }
    const data = path.endsWith("/auth/me")
      ? { id: "test-user", email: "test@example.com" }
      : [];
    await route.fulfill({ json: { data } });
  });
  await page.goto("/chat/test-conversation");
  const modes = page.getByRole("radiogroup", { name: "聊天操作" });
  await expect(modes.getByRole("radio", { name: "知识问答" })).toBeChecked();
  await modes.getByText("导入论文").click();
  await expect(modes.getByRole("radio", { name: "导入论文" })).toBeChecked();
  await expect(
    page.getByPlaceholder("输入论文标题、arXiv 编号或链接…"),
  ).toBeVisible();
  await modes.getByText("知识问答").click();
  await expect(page.getByPlaceholder("提出你的研究问题…")).toBeVisible();
  await modes.getByText("导入论文").click();
  await page
    .getByPlaceholder("输入论文标题、arXiv 编号或链接…")
    .fill("1706.03762");
  await page.getByRole("button", { name: "导入论文", exact: true }).click();
  await expect(page.getByText("导入完成", { exact: true })).toBeVisible();
});
