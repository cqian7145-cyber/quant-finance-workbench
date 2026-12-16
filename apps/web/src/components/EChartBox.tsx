import React, { useEffect, useRef } from "react";
import * as echarts from "echarts";

interface Props {
  option: echarts.EChartsOption;
  height?: number;
  dark?: boolean;
}

export const EChartBox: React.FC<Props> = ({ option, height = 300, dark = true }) => {
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const inst = echarts.init(el, dark ? "dark" : undefined, { renderer: "canvas" });
    inst.setOption({
      backgroundColor: "transparent",
      textStyle: {
        fontFamily: "'JetBrains Mono', 'Inter', sans-serif",
      },
      tooltip: {
        backgroundColor: dark ? "rgba(9, 13, 22, 0.92)" : "rgba(255, 255, 255, 0.95)",
        borderColor: dark ? "rgba(56, 189, 248, 0.28)" : "rgba(148, 163, 184, 0.35)",
        borderWidth: 1,
        textStyle: {
          color: dark ? "#e2e8f0" : "#0f172a",
          fontSize: 11,
          fontFamily: "'JetBrains Mono', monospace",
        },
        ...(typeof option.tooltip === "object" && !Array.isArray(option.tooltip) ? option.tooltip : {}),
      },
      ...option,
    });
    const onResize = () => inst.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      inst.dispose();
    };
  }, [option, dark]);

  return <div ref={ref} style={{ height: `${height}px`, width: "100%" }} />;
};
