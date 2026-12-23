import jassimp.*;
import java.awt.image.BufferedImage;
import java.io.*;
import java.nio.*;
import java.nio.file.*;
import java.util.*;

/**
 * World Editor: reads 3D models with the library the installed game reads them with (jassimp64.dll) and writes
 * plain points and triangles, or draws a picture. Nothing of the game is in this class; the game itself is not started.
 * Arguments: the library, the list, the output (little endian, read by pzwe/models.py). A line per model, split by tabs:
 * file, mesh name, post process flags; for a picture also the texture, width, height and the 12 numbers of the matrix
 * that takes a point to the picture (x to the right, y down, depth away from the eye).
 * Per model: the number of points (for a picture its width), -1 when it cannot be read.
 */
public final class WorldEdMesh {
    static final class Lib extends JassimpLibraryLoader {
        final String path;

        Lib(String path) { this.path = path; }

        @Override
        public void loadLibrary() { System.load(path); }
    }

    static AiNode named(AiNode n, String name) {
        if (n.getName().equalsIgnoreCase(name)) return n;
        for (AiNode c : n.getChildren()) {
            AiNode hit = named(c, name);
            if (hit != null) return hit;
        }
        return null;
    }

    static AiNode owner(AiNode n, int mesh) {
        for (int i : n.getMeshes()) if (i == mesh) return n;
        for (AiNode c : n.getChildren()) {
            AiNode hit = owner(c, mesh);
            if (hit != null) return hit;
        }
        return null;
    }

    static AiMesh pick(AiScene s, AiNode root, String name) {
        if (s.getNumMeshes() == 0) return null;
        if (name.isEmpty()) {
            for (AiMesh m : s.getMeshes()) if (m.hasBones()) return m;
            return s.getMeshes().get(0);
        }
        for (AiMesh m : s.getMeshes()) if (m.getName().equalsIgnoreCase(name)) return m;
        AiNode n = named(root, name);
        return n != null && n.getNumMeshes() == 1 ? s.getMeshes().get(n.getMeshes()[0]) : null;
    }

    static double[] matrix(AiMatrix4f m) {
        double[] r = new double[16];
        for (int i = 0; i < 16; i++) r[i] = m.get(i / 4, i % 4);
        return r;
    }

    static double[] mul(double[] a, double[] b) {
        double[] r = new double[16];
        for (int i = 0; i < 16; i++) for (int k = 0; k < 4; k++) r[i] += a[i / 4 * 4 + k] * b[k * 4 + i % 4];
        return r;
    }

    public static void main(String[] a) throws Exception {
        Jassimp.setLibraryLoader(new Lib(a[0]));
        AiBuiltInWrapperProvider wrap = new AiBuiltInWrapperProvider();
        try (DataOutputStream out = new DataOutputStream(new BufferedOutputStream(new FileOutputStream(a[2]), 1 << 16))) {
            for (String line : Files.readAllLines(Path.of(a[1]))) {
                String[] q = line.split("\t", -1);
                ByteBuffer b = null;
                try {
                    b = one(q[0], q[1], q[2], wrap);
                    if (b != null && q.length > 3) b = draw(b.rewind(), q);
                } catch (Throwable e) {
                    System.err.println(q[0] + ": " + e);
                }
                out.write(b == null ? new byte[] {-1, -1, -1, -1} : b.array());
            }
        }
    }

    static ByteBuffer one(String file, String name, String flags, AiBuiltInWrapperProvider wrap) throws Exception {
        EnumSet<AiPostProcessSteps> steps = EnumSet.of(AiPostProcessSteps.FIND_INSTANCES, AiPostProcessSteps.MAKE_LEFT_HANDED,
            AiPostProcessSteps.LIMIT_BONE_WEIGHTS, AiPostProcessSteps.TRIANGULATE, AiPostProcessSteps.OPTIMIZE_MESHES,
            AiPostProcessSteps.REMOVE_REDUNDANT_MATERIALS, AiPostProcessSteps.JOIN_IDENTICAL_VERTICES);
        for (String f : flags.split(";")) {
            if (f.startsWith("+")) steps.add(AiPostProcessSteps.valueOf(f.substring(1)));
            if (f.startsWith("-")) steps.remove(AiPostProcessSteps.valueOf(f.substring(1)));
        }
        AiScene s = Jassimp.importFile(file, steps);
        AiNode root = s.getSceneRoot(wrap);
        AiMesh m = pick(s, root, name);
        if (m == null) return null;
        AiNode n = owner(root, s.getMeshes().indexOf(m));
        double[] t = null;
        for (; n != null; n = n.getParent()) {   // the game multiplies them in this order
            double[] one = matrix(n.getTransform(wrap));
            t = t == null ? one : mul(t, one);
        }
        int v = m.getNumVertices(), f = m.getNumFaces();
        ByteBuffer b = ByteBuffer.allocate(8 + v * 20 + f * 12).order(ByteOrder.LITTLE_ENDIAN);
        b.putInt(v).putInt(f);
        for (int i = 0; i < v; i++) {
            double x = m.getPositionX(i), y = m.getPositionY(i), z = m.getPositionZ(i);
            for (int r = 0; r < 3; r++) {
                b.putFloat((float) (t == null ? (r == 0 ? x : r == 1 ? y : z) : t[r * 4] * x + t[r * 4 + 1] * y + t[r * 4 + 2] * z + t[r * 4 + 3]));
            }
            b.putFloat(m.hasTexCoords(0) ? m.getTexCoordU(i, 0) : 0F).putFloat(m.hasTexCoords(0) ? 1F - m.getTexCoordV(i, 0) : 0F);
        }
        for (int i = 0; i < f; i++) for (int k = 2; k >= 0; k--) b.putInt(m.getFaceNumIndices(i) == 3 ? m.getFaceVertex(i, k) : 0);
        return b;
    }

    static final int FINE = 2;  // drawn so many times larger, then made smaller

    static ByteBuffer draw(ByteBuffer b, String[] q) throws Exception {
        BufferedImage tex = q[3].isEmpty() ? null : javax.imageio.ImageIO.read(new File(q[3]));
        int w = Integer.parseInt(q[4]), h = Integer.parseInt(q[5]), W = w * FINE, H = h * FINE, v = b.getInt(), f = b.getInt();
        double[] m = new double[16];  // the last row: height above the floor; what is below it is not seen
        for (int i = 0; i < 16; i++) m[i] = 6 + i < q.length ? Double.parseDouble(q[6 + i]) * FINE : 0;
        double[][] p = new double[v][6];
        for (double[] c : p) {
            double x = b.getFloat(), y = b.getFloat(), z = b.getFloat();
            for (int i = 0; i < 3; i++) c[i] = m[i * 4] * x + m[i * 4 + 1] * y + m[i * 4 + 2] * z + m[i * 4 + 3];
            c[3] = b.getFloat();
            c[4] = b.getFloat();
            c[5] = m[12] * x + m[13] * y + m[14] * z + m[15];
        }
        int[] pic = new int[W * H];
        double[] deep = new double[W * H];
        Arrays.fill(deep, Double.MAX_VALUE);
        int tw = tex == null ? 1 : tex.getWidth(), th = tex == null ? 1 : tex.getHeight();
        int[] t = tex == null ? new int[] {0xffb0b0b0} : tex.getRGB(0, 0, tw, th, null, 0, tw);
        for (int i = 0; i < f; i++) {
            double[] A = p[b.getInt()], B = p[b.getInt()], C = p[b.getInt()];
            double ux = B[0] - A[0], uy = B[1] - A[1], uz = B[2] - A[2], vx = C[0] - A[0], vy = C[1] - A[1], vz = C[2] - A[2];
            double nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx, len = Math.sqrt(nx * nx + ny * ny + nz * nz);
            if (Math.abs(nz) < 1e-9 || len == 0) continue;
            double sign = nz > 0 ? -1 / len : 1 / len;  // the side turned to the eye
            double shine = .66 + .34 * Math.max(0, sign * (-.35 * nx - .8 * ny - .49 * nz));
            int x0 = (int) Math.max(0, Math.floor(Math.min(A[0], Math.min(B[0], C[0])))), x1 = (int) Math.min(W - 1, Math.ceil(Math.max(A[0], Math.max(B[0], C[0]))));
            int y0 = (int) Math.max(0, Math.floor(Math.min(A[1], Math.min(B[1], C[1])))), y1 = (int) Math.min(H - 1, Math.ceil(Math.max(A[1], Math.max(B[1], C[1]))));
            for (int y = y0; y <= y1; y++) {
                for (int x = x0; x <= x1; x++) {
                    double dx = x + .5 - A[0], dy = y + .5 - A[1], g = (dx * vy - dy * vx) / nz, k = (ux * dy - uy * dx) / nz;
                    if (g < -1e-6 || k < -1e-6 || g + k > 1 + 1e-6) continue;
                    double d = A[2] + g * uz + k * vz;
                    if (d >= deep[y * W + x] || A[5] + g * (B[5] - A[5]) + k * (C[5] - A[5]) < -FINE) continue;
                    double tu = A[3] + g * (B[3] - A[3]) + k * (C[3] - A[3]), tv = A[4] + g * (B[4] - A[4]) + k * (C[4] - A[4]);
                    int c = t[Math.floorMod((int) Math.floor(tv * th), th) * tw + Math.floorMod((int) Math.floor(tu * tw), tw)];
                    if (c >>> 24 < 100) continue;
                    deep[y * W + x] = d;
                    pic[y * W + x] = 0xff000000 | (int) ((c >> 16 & 255) * shine) << 16 | (int) ((c >> 8 & 255) * shine) << 8 | (int) ((c & 255) * shine);
                }
            }
        }
        ByteBuffer out = ByteBuffer.allocate(8 + w * h * 4).order(ByteOrder.LITTLE_ENDIAN).putInt(w).putInt(h);
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                int n = 0, red = 0, green = 0, blue = 0;
                for (int k = 0; k < FINE * FINE; k++) {
                    int c = pic[(y * FINE + k / FINE) * W + x * FINE + k % FINE];
                    if (c == 0) continue;
                    n++;
                    red += c >> 16 & 255;
                    green += c >> 8 & 255;
                    blue += c & 255;
                }
                int d = Math.max(1, n);
                out.put((byte) (red / d)).put((byte) (green / d)).put((byte) (blue / d)).put((byte) (n * 255 / (FINE * FINE)));
            }
        }
        return out;
    }
}
