// 这个文件是应用的入口页，把全局后端连接和整体控制台外壳组合起来。
import { BackendProvider } from "@/components/backend-provider";
import { Workspace } from "@/components/workspace";

export default function Home() {
  return (
    <BackendProvider>
      <Workspace />
    </BackendProvider>
  );
}
