import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { GoogleGenAI } from "@google/genai";
import { z } from "zod";

const ai = new GoogleGenAI({ apiKey: process.env.GOOGLE_AI_API_KEY });

const server = new McpServer({
  name: "gemini-assistant",
  version: "1.0.0",
});

// 文字對話
server.tool(
  "gemini_chat",
  "使用 Gemini 2.0 Flash 回答問題、翻譯、分析文字",
  {
    prompt: z.string().describe("問題或指令（中英文皆可）"),
  },
  async ({ prompt }) => {
    const response = await ai.models.generateContent({
      model: "gemini-2.0-flash",
      contents: prompt,
    });
    return {
      content: [{ type: "text", text: response.text }],
    };
  }
);

// 圖片生成
server.tool(
  "gemini_generate_image",
  "使用 Imagen 3 生成圖片，回傳 base64 圖片資料",
  {
    prompt: z.string().describe("圖片描述（建議用英文以獲得最佳效果）"),
  },
  async ({ prompt }) => {
    const response = await ai.models.generateImages({
      model: "imagen-3.0-generate-002",
      prompt,
      config: { numberOfImages: 1 },
    });
    const base64 = response.generatedImages[0].image.imageBytes;
    return {
      content: [
        { type: "text", text: `圖片已生成！（base64 格式）\n\ndata:image/png;base64,${base64}` },
      ],
    };
  }
);

// 翻譯
server.tool(
  "gemini_translate",
  "使用 Gemini 翻譯文字",
  {
    text: z.string().describe("要翻譯的文字"),
    target_language: z.string().describe("目標語言，例如：繁體中文、English、日本語"),
  },
  async ({ text, target_language }) => {
    const response = await ai.models.generateContent({
      model: "gemini-2.0-flash",
      contents: `請將以下文字翻譯成${target_language}，只回覆翻譯結果，不要加任何說明：\n\n${text}`,
    });
    return {
      content: [{ type: "text", text: response.text }],
    };
  }
);

// 圖片分析
server.tool(
  "gemini_analyze_image",
  "使用 Gemini 分析圖片內容（傳入圖片 URL）",
  {
    image_url: z.string().describe("圖片的公開 URL"),
    question: z.string().optional().default("請描述這張圖片的內容").describe("想問關於圖片的問題"),
  },
  async ({ image_url, question }) => {
    const response = await ai.models.generateContent({
      model: "gemini-2.0-flash",
      contents: [
        { text: question },
        { inlineData: { mimeType: "image/jpeg", data: await fetchImageAsBase64(image_url) } },
      ],
    });
    return {
      content: [{ type: "text", text: response.text }],
    };
  }
);

async function fetchImageAsBase64(url) {
  const res = await fetch(url);
  const buf = await res.arrayBuffer();
  return Buffer.from(buf).toString("base64");
}

const transport = new StdioServerTransport();
await server.connect(transport);
