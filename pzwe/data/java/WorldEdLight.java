import java.io.*;
import java.nio.*;
import java.nio.file.*;
import zombie.iso.LightingJNI;

/**
 * World Editor: asks the light library of the installed game (Lighting64.dll) how light spreads over a piece of map.
 * Nothing of the game is in this class; the game itself is not started.
 * Arguments: the library, the input file, the output file (little endian, written and read by pzwe/light.py).
 */
public final class WorldEdLight {
    // N, NW, W, SW, S, SE, E, NE: the order of the game's IsoDirections
    static final int[] DX = {0, -1, -1, -1, 0, 1, 1, 1}, DY = {-1, -1, 0, 1, 1, 1, 0, -1};
    static final int FLOOR = 1, SOLID = 2, WALL_N = 4, WALL_W = 8, WIN_N = 16, WIN_W = 32, DOOR_N = 64, DOOR_W = 128,
        OPEN = 256, STAIRS = 512, SKY = 1024;
    static int w, h, z0, levels, ox, oy, ow, oh, oz;
    static final int LOOKS = 48;  // the player is moved at most so many times
    static short[] flags;      // -1: there is no square
    static int[] room;

    /** Ids of buildings and rooms look like the game's own: the cell above, the number below. */
    static long id(int n) { return 1L << 32 | n; }

    static int at(int x, int y, int z) {
        return x < 0 || y < 0 || x >= w || y >= h || z < 0 || z >= levels ? -1 : flags[(z * h + y) * w + x];
    }

    static boolean shutN(int f) { return (f & WALL_N) != 0 || (f & DOOR_N) != 0 && (f & OPEN) == 0; }

    static boolean shutW(int f) { return (f & WALL_W) != 0 || (f & DOOR_W) != 0 && (f & OPEN) == 0; }

    /** Can light go from (x, y) to its neighbour across one side? */
    static boolean side(int x, int y, int dx, int dy, int z) {
        int a = at(x, y, z), b = at(x + dx, y + dy, z);
        if (a == -1) a = 0;
        if (b == -1) b = 0;
        if ((b & SOLID) != 0) return false;
        return dx == 0 ? !shutN(dy < 0 ? a : b) : !shutW(dx < 0 ? a : b);
    }

    static boolean free(int x, int y, int dx, int dy, int z) {
        if (dx == 0 || dy == 0) return side(x, y, dx, dy, z);
        return side(x, y, dx, 0, z) && side(x + dx, y, 0, dy, z) && side(x, y, 0, dy, z) && side(x, y + dy, dx, 0, z);
    }

    public static void main(String[] a) throws Exception {
        ByteBuffer in = ByteBuffer.wrap(Files.readAllBytes(Path.of(a[1]))).order(ByteOrder.LITTLE_ENDIAN);
        int frames = in.getInt(), cx = in.getInt(), cy = in.getInt();
        w = in.getInt(); h = in.getInt(); z0 = in.getInt(); levels = in.getInt();
        ox = in.getInt(); oy = in.getInt(); ow = in.getInt(); oh = in.getInt(); oz = in.getInt();
        int sky = in.getInt();
        float ambient = in.getFloat(), night = in.getFloat();
        int n = w * h * levels;
        flags = new short[n];
        room = new int[n];
        for (int i = 0; i < n; i++) flags[i] = in.getShort();
        for (int i = 0; i < n; i++) room[i] = in.getInt();
        System.load(a[0]);
        LightingJNI.configure(0.005F);
        float[] sum = new float[ow * oh * 4];
        boolean[] done = new boolean[ow * oh];
        for (int i = 0; i < done.length; i++) done[i] = (at(ox + i % ow, oy + i / ow, oz - z0) & SOLID) != 0;
        int looks = 0;
        try {
            // The library lights only what a player sees: the player is moved until every square has been looked at.
            for (int eye = (oh / 2) * ow + ow / 2; eye >= 0 && looks < LOOKS; eye = next(done)) {
                int ex = ox + eye % ow, ey = oy + eye / ow;
                done[eye] = true;
                for (int f = 0; f < (looks == 0 ? frames : 2); f++) {
                    LightingJNI.stateBeginUpdate(0, cx, cy, w / 8, h / 8);
                    LightingJNI.playerSet(cx * 8 + ex + .5F, cy * 8 + ey + .5F, oz + 32F, 0F, 1F, false, false, false, false, 0F, 100F, 1F);
                    LightingJNI.stateEndFrame(1F, 1F, 1F, ambient, night, 100F, 100F, true, 100F, sky);
                    if (looks == 0 && f == 0) {
                        chunks(cx, cy, sky);
                        lights(in);
                    }
                    LightingJNI.stateEndUpdate();
                    LightingJNI.DoLightingUpdateNew(System.nanoTime(), true);
                }
                looks++;
                look(cx, cy, sum, done);
            }
        } finally {
            LightingJNI.destroy();
        }
        ByteBuffer out = ByteBuffer.allocate(sum.length * 4).order(ByteOrder.LITTLE_ENDIAN);
        for (int i = 0; i < done.length; i++) if (done[i] && sum[i * 4 + 3] == 0F) sum[i * 4 + 3] = 1F;
        for (float v : sum) out.putFloat(v);
        Files.write(Path.of(a[2]), out.array());
    }

    /** The next square nobody has looked at, the one with most such squares around it. */
    static int next(boolean[] done) {
        int best = -1, most = -1;
        for (int i = 0; i < done.length; i++) {
            if (done[i]) continue;
            int n = 0, x = i % ow, y = i / ow;
            for (int dy = -3; dy <= 3; dy++) {
                for (int dx = -3; dx <= 3; dx++) {
                    if (x + dx >= 0 && x + dx < ow && y + dy >= 0 && y + dy < oh && !done[(y + dy) * ow + x + dx]) n++;
                }
            }
            if (n > most) {
                most = n;
                best = i;
            }
        }
        return best;
    }

    static void look(int cx, int cy, float[] sum, boolean[] done) {
        int[] ints = new int[128];
        for (int y = 0; y < oh; y++) {
            for (int x = 0; x < ow; x++) {
                int i = y * ow + x, X = cx * 8 + ox + x, Y = cy * 8 + oy + y;
                if (at(ox + x, oy + y, oz - z0) == -1) {
                    done[i] = true;
                    for (int c = 0; c < 4; c++) sum[i * 4 + c] = -1F;
                    continue;
                }
                LightingJNI.getSquareLighting(0, X, Y, oz + 32, ints);
                done[i] |= LightingJNI.getCouldSee(0, X, Y, oz + 32);
                for (int c = 0; c < 3; c++) sum[i * 4 + c] = Math.max(sum[i * 4 + c], LightingJNI.getLightInfo(0, X, Y, oz + 32, c));
            }
        }
    }

    static void chunks(int cx, int cy, int sky) {
        for (int j = 0; j < h; j += 8) {
            for (int i = 0; i < w; i += 8) {
                LightingJNI.chunkBeginUpdate(cx + i / 8, cy + j / 8, z0 + 32, z0 + levels - 1 + 32);
                for (int z = 0; z < levels; z++) {
                    LightingJNI.chunkLevelBeginUpdate(z + z0 + 32);
                    for (int y = 0; y < 8; y++) {
                        for (int x = 0; x < 8; x++) square(i + x, j + y, z, x, y, sky);
                    }
                    LightingJNI.chunkLevelEndUpdate();
                }
                LightingJNI.chunkEndUpdate();
            }
        }
    }

    static void square(int x, int y, int z, int lx, int ly, int sky) {
        int f = at(x, y, z), level = z + z0 + 32;
        if (f == -1) {
            LightingJNI.squareSetNull(lx, ly, level);
            return;
        }
        int above = at(x, y, z + 1), sight = 0, matrix = 0;
        boolean up = above == -1 || (above & FLOOR) == 0, down = (f & FLOOR) == 0;
        for (int d = 0; d < 8; d++) if (free(x, y, DX[d], DY[d], z)) sight |= 1 << d;
        for (int dz = -1; dz <= 1; dz++) {
            for (int dy = -1; dy <= 1; dy++) {
                for (int dx = -1; dx <= 1; dx++) {
                    if (dx == 0 && dy == 0 && dz == 0) continue;
                    boolean shut = dx != 0 || dy != 0 ? !free(x, y, dx, dy, z) : false;
                    if (dz > 0) {
                        int over = at(x + dx, y + dy, z + 1);
                        shut |= !up && (over == -1 || (over & FLOOR) != 0);
                    } else if (dz < 0) {
                        shut |= !down;
                    }
                    if (shut) matrix |= 1 << (dx + 1) + (dy + 1) * 3 + (dz + 1) * 9;
                }
            }
        }
        int r = room[(z * h + y) * w + x];
        boolean open = (f & SKY) != 0;
        LightingJNI.squareBeginUpdate(lx, ly, level);
        LightingJNI.squareSet(sight, up, down, (f & STAIRS) != 0, matrix, r == 0 ? -1L : id(r >> 12), r == 0 ? -1L : id(r & 4095), open ? sky : 0, open);
        float tw = 0F, tn = 0F;
        boolean isOpen = (f & OPEN) != 0;
        if ((f & DOOR_N) != 0) {
            LightingJNI.squareAddDoor(true, isOpen, isOpen);
            if (!isOpen) tn = 0.15F;
        }
        if ((f & DOOR_W) != 0) {
            LightingJNI.squareAddDoor(false, isOpen, isOpen);
            if (!isOpen) tw = 0.15F;
        }
        if ((f & WIN_N) != 0) LightingJNI.squareAddWindow(true, false, false);
        if ((f & WIN_W) != 0) LightingJNI.squareAddWindow(false, false, false);
        LightingJNI.squareSetLightTransmission(0F, 0F, 0F, tw, 0F, 0F, 0F, 0F, tn, 0F, 0F, 0F, 0F, 0F, 0F, 0F, 0F, 0F, 0F, 0F);
        LightingJNI.squareEndUpdate();
    }

    static void lights(ByteBuffer in) {
        int n = in.getInt();
        for (int i = 0; i < n; i++) {
            int x = in.getInt(), y = in.getInt(), z = in.getInt(), radius = in.getInt();
            // the game doubles the colour of its lights the same way
            float r = Math.min(1F, in.getFloat() * 2), g = Math.min(1F, in.getFloat() * 2), b = Math.min(1F, in.getFloat() * 2);
            LightingJNI.addLight(i + 1, x, y, z + 32, radius, r, g, b, -1, true);
        }
        n = in.getInt();
        for (int i = 0; i < n; i++) {
            int r = in.getInt();
            LightingJNI.addRoomLight(100000 + i, id(r >> 12), id(r & 4095), in.getInt(), in.getInt(), in.getInt() + 32, in.getInt(), in.getInt(), true);
        }
    }
}
