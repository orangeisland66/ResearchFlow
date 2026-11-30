import { test, expect } from "@playwright/test";
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { execFileSync } from "node:child_process";

test("researcher journey: upload, diagnose, chat, approve and export", async ({
  page,
  request,
}) => {
  const health = await request.get("/health");
  expect((await health.json()).llm_provider).toBe("demo");
  const artifacts = resolve("../artifacts/acceptance");
  mkdirSync(artifacts, { recursive: true });
  const pdfPath = resolve("/tmp/researchflow-browser-sample.pdf");
  const python =
    process.env.RF_PYTHON ||
    (existsSync(resolve("../.venv/bin/python"))
      ? resolve("../.venv/bin/python")
      : "python3");
  execFileSync(python, [
    "-c",
    `import pymupdf\nd=pymupdf.open();p=d.new_page();p.insert_text((40,50),'Synthetic demonstration paper.\\nGaussian splatting reconstructs 3D medical images.\\nSparse views remain a limitation; no clinical validation is reported.');d.save('${pdfPath}');d.close()`,
  ]);
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/login");
  await page.getByRole("button", { name: "创建账号", exact: true }).click();
  await page
    .getByPlaceholder("researcher@example.com")
    .fill(`browser-${Date.now()}@example.com`);
  await page.getByPlaceholder("至少 10 位字符").fill("ResearchFlow-test-2026");
  await page.getByRole("button", { name: "创建空间", exact: true }).click();
  await expect(page).toHaveURL(/overview/);
  await page
    .getByRole("link", { name: "文献库", exact: false })
    .first()
    .click();
  await page.locator("input[type=file]").setInputFiles(pdfPath);
  await expect(
    page.getByRole("button", { name: /researchflow-browser-sample.pdf/ }),
  ).toBeVisible({ timeout: 30000 });
  await expect(page.getByText("已索引", { exact: true }).last()).toBeVisible();
  await page.screenshot({
    path: artifacts + "/library-desktop.png",
    fullPage: true,
    animations: "disabled",
  });
  await page.getByRole("link", { name: "检索实验室", exact: true }).click();
  await page.getByRole("button", { name: /BM25.*精确匹配/ }).click();
  await page
    .getByPlaceholder(
      "输入问题、方法名称或原文关键词，例如：Gaussian Splatting 在医学影像中的局限",
    )
    .fill("论文创新点是什么");
  await page.getByRole("button", { name: "开始检索", exact: true }).click();
  await expect(page.getByText(/BM25 未匹配到关键词/).last()).toBeVisible();
  await page.screenshot({
    path: artifacts + "/retrieval-diagnostics.png",
    fullPage: true,
    animations: "disabled",
  });
  await page
    .getByRole("button", { name: "切换到 Hybrid", exact: true })
    .click();
  await page.getByRole("button", { name: "对比三种策略", exact: true }).click();
  await expect(page.locator(".comparison-grid")).toBeVisible();
  await expect(
    page.getByText("重合率衡量证据集合的一致程度", { exact: false }),
  ).toBeVisible();
  const experimentDownload = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "导出实验 JSON", exact: true })
    .click();
  await (
    await experimentDownload
  ).saveAs(artifacts + "/retrieval-experiment.json");
  const snapshot = JSON.parse(
    readFileSync(artifacts + "/retrieval-experiment.json", "utf8"),
  );
  expect(snapshot.request.rerank_candidates).toBe(20);
  expect(Object.keys(snapshot.results)).toEqual(["dense", "bm25", "hybrid"]);
  expect(snapshot.comparison).toHaveLength(3);
  await page.screenshot({
    path: artifacts + "/retrieval-comparison.png",
    fullPage: true,
    animations: "disabled",
  });
  await page.getByRole("link", { name: "知识问答", exact: true }).click();
  await page
    .getByPlaceholder("提出你的研究问题…")
    .fill("What are the method and limitations?");
  await page.getByRole("button", { name: "发送问题", exact: true }).click();
  await expect(page.getByText("回答已保存", { exact: true })).toBeVisible({
    timeout: 30000,
  });
  await expect(page.locator(".message.assistant .markdown-body")).toContainText(
    "Gaussian",
  );
  await page.locator(".message.assistant .citation").first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page
    .getByRole("button", { name: "查看前后文", exact: true })
    .first()
    .click();
  await expect(page.getByRole("region", { name: "证据前后文" })).toContainText(
    "当前命中",
  );
  await page.screenshot({
    path: artifacts + "/evidence-context.png",
    fullPage: true,
    animations: "disabled",
  });
  await page.getByRole("button", { name: "Close this dialog" }).click();
  await page.screenshot({
    path: artifacts + "/chat-desktop.png",
    fullPage: true,
    animations: "disabled",
  });
  await page.getByRole("link", { name: "研究任务", exact: true }).click();
  await page.getByRole("button", { name: "创建研究任务", exact: true }).click();
  await page
    .getByPlaceholder(
      "例如：比较这些论文在医学影像重建中的方法、实验设置和局限",
    )
    .fill("Gaussian Splatting：方法与证据局限（验收示例）");
  await page.getByRole("button", { name: "开始规划", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "确认计划并继续", exact: true }),
  ).toBeVisible({ timeout: 30000 });
  await page
    .getByRole("button", { name: "确认计划并继续", exact: true })
    .click();
  await expect(
    page.getByRole("link", { name: "阅读研究报告", exact: true }),
  ).toBeVisible({ timeout: 30000 });
  await page.screenshot({
    path: artifacts + "/research-progress.png",
    fullPage: true,
    animations: "disabled",
  });
  await page.getByRole("link", { name: "阅读研究报告", exact: true }).click();
  await expect(page.locator(".report-document")).toContainText("研究摘要");
  await expect(page.locator(".el-notification")).toHaveCount(0);
  await expect(page.locator(".el-message")).toHaveCount(0);
  await page.screenshot({
    path: artifacts + "/report-desktop.png",
    fullPage: true,
    animations: "disabled",
  });
  const downloadEvent = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出 PDF", exact: true }).click();
  const file = await downloadEvent;
  await file.saveAs(artifacts + "/workflow-report.pdf");
  await page.getByRole("link", { name: "研究概览", exact: true }).click();
  await page.waitForLoadState("networkidle");
  await expect(page.locator(".el-message")).toHaveCount(0);
  await page.screenshot({
    path: artifacts + "/overview-desktop.png",
    fullPage: true,
    animations: "disabled",
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({
    path: artifacts + "/overview-mobile.png",
    fullPage: true,
    animations: "disabled",
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth + 1,
    ),
  ).toBe(true);
  await page.getByRole("button", { name: "打开导航", exact: true }).click();
  await page
    .getByRole("link", { name: "文献库", exact: false })
    .first()
    .click();
  await page.screenshot({
    path: artifacts + "/library-mobile.png",
    fullPage: true,
    animations: "disabled",
  });
  expect(errors).toEqual([]);
});
