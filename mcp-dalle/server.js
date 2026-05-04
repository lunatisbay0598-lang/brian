import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import OpenAI from "openai";
import { z } from "zod";

const openai = new OpenAI({ apiKey: process.env.OPENAI_API_KEY });

const server = new McpServer({
  name: "dalle-image-generator",
  version: "1.0.0",
});

server.tool(
  "generate_image",
  "使用 DALL-E 3 生成圖片，回傳圖片 URL",
  {
    prompt: z.string().describe("圖片描述（中英文皆可）"),
    size: z.enum(["1024x1024", "1792x1024", "1024x1792"]).optional().default("1024x1024"),
    quality: z.enum(["standard", "hd"]).optional().default("standard"),
  },
  async ({ prompt, size, quality }) => {
    const response = await openai.images.generate({
      model: "dall-e-3",
      prompt,
      n: 1,
      size,
      quality,
    });
    const url = response.data[0].url;
    const revised = response.data[0].revised_prompt;
    return {
      content: [
        {
          type: "text",
          text: `圖片已生成！\n\n🖼️ URL: ${url}\n\n📝 實際使用的提示詞: ${revised}`,
        },
      ],
    };
  }
);

const transport = new StdioServerTransport();
await server.connect(transport);
