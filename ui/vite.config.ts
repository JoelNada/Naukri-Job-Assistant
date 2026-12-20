import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import { viteSingleFile } from "vite-plugin-singlefile";

// One self-contained file, so the app needs no local web server and no internet to show its interface.
export default defineConfig({
  plugins: [react(), tailwindcss(), viteSingleFile()],
  // BoardUI components import each other through "@/".
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
});
