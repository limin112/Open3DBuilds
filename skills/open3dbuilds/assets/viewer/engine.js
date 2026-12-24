// Everything the pages use from three.js, cannon-es and fflate. tools/bundle.mjs turns it into viewer.min.js.

/**
 * Does the processor have to draw, because the browser cannot use a graphics card? That happens in virtual
 * machines and over remote desktops. Shadows and smooth edges then take most of the time, and clicks wait.
 */
export function drawsWithoutCard() {
  const gl = document.createElement('canvas').getContext('webgl2');
  if (!gl) return false;
  let name = gl.getParameter(gl.RENDERER);
  const real = name === 'WebKit WebGL' && gl.getExtension('WEBGL_debug_renderer_info');
  if (real) name = gl.getParameter(real.UNMASKED_RENDERER_WEBGL);
  gl.getExtension('WEBGL_lose_context')?.loseContext();
  return /swiftshader|llvmpipe|softpipe|basic render/i.test(name);
}

export {
  Scene,
  OrthographicCamera,
  WebGLRenderer,
  MeshStandardMaterial,
  MeshBasicMaterial,
  LineBasicMaterial,
  BufferGeometry,
  BufferAttribute,
  Float32BufferAttribute,
  Mesh,
  DoubleSide,
  LineSegments,
  Line,
  EdgesGeometry,
  Group,
  Box3,
  Matrix4,
  Vector3,
  Vector2,
  Quaternion,
  Color,
  DirectionalLight,
  HemisphereLight,
  PlaneGeometry,
  PCFSoftShadowMap,
  VSMShadowMap,
  Plane,
  ShadowMaterial,
  Raycaster,
  BoxGeometry,
  SphereGeometry,
  ArrowHelper,
  PMREMGenerator,
  SRGBColorSpace,
  GridHelper,
  CanvasTexture,
  LinearFilter,
  Sprite,
  SpriteMaterial,
} from 'three';
export { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
export { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
export { toCreasedNormals } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
export { World, Body, Plane as Ground, Vec3, Box, Quaternion as RigidQuaternion } from 'cannon-es';
export { unzipSync, zipSync, strToU8 } from 'fflate';
