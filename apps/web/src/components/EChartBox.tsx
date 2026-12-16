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
