import { Color } from "three";
import { usePalette } from "@/styles/appearance";

/** Draw the antialiased world grid on the floor to avoid a second depth plane. */
export function WorkshopFloor() {
  const colors = usePalette();
  return (
    <mesh
      name="workbench-floor"
      rotation={[-Math.PI / 2, 0, 0]}
      position={[0, -0.025, 0]}
    >
      <planeGeometry args={[200, 200]} />
      <meshBasicMaterial
        key={colors.mode}
        color={colors.ground}
        toneMapped={false}
        onBeforeCompile={(shader) => {
          shader.uniforms.gridColor = { value: new Color(colors.minor) };
          shader.uniforms.mainColor = { value: new Color(colors.major) };
          shader.vertexShader =
            "varying vec2 floorPoint;\n" +
            shader.vertexShader.replace(
              "#include <begin_vertex>",
              "#include <begin_vertex>\nfloorPoint=position.xy;",
            );
          shader.fragmentShader =
            "varying vec2 floorPoint; uniform vec3 gridColor, mainColor;\n" +
            shader.fragmentShader.replace(
              "#include <color_fragment>",
              `#include <color_fragment>
        vec2 scaled=floorPoint*2.0;
        vec2 fw=max(fwidth(scaled), vec2(0.0001));
        vec2 cell=abs(fract(scaled-0.5)-0.5)/fw;
        float fade=1.0-smoothstep(0.15,1.2,max(fw.x,fw.y));
        float gridStroke=1.0-smoothstep(0.0,1.05,min(cell.x,cell.y));
        vec2 axes=abs(scaled)/fw;
        float mainStroke=1.0-smoothstep(0.35,1.6,min(axes.x,axes.y));
        diffuseColor.rgb=mix(diffuseColor.rgb,gridColor,gridStroke*fade*0.83);
        diffuseColor.rgb=mix(diffuseColor.rgb,mainColor,mainStroke*fade*0.82);`,
            );
        }}
      />
    </mesh>
  );
}
