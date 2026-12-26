import './style.css';
export const metadata = { title: '验证笔记 · 反馈实验' };
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
