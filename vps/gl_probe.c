/* Probe the 32-bit OpenGL path used by WineD3D. No Steam or game needed. */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <X11/Xlib.h>
#include <GL/gl.h>
#include <GL/glx.h>

_Static_assert(sizeof(void *) == 4, "Compile the probe with -m32");
enum { WIDTH = 640, HEIGHT = 360, FRAMES = 60 };

static int fail(const char *stage) {
    fprintf(stderr, "GLX32: %s\n", stage);
    return 1;
}

static void draw(void) {
    glClear(GL_COLOR_BUFFER_BIT);
    glColor3ub(0, 255, 0);
    glBegin(GL_TRIANGLES);
    glVertex2f(-0.8f, -0.8f);
    glVertex2f( 0.8f, -0.8f);
    glVertex2f( 0.0f,  0.8f);
    glEnd();
}

int main(void) {
    Display *display = XOpenDisplay(NULL);
    if (!display) return fail("display X11 non disponibile");
    int attrs[] = {GLX_RGBA, GLX_DOUBLEBUFFER, GLX_RED_SIZE, 8, GLX_GREEN_SIZE, 8,
                   GLX_BLUE_SIZE, 8, None};
    XVisualInfo *vi = glXChooseVisual(display, DefaultScreen(display), attrs);
    if (!vi) return fail("visuale GLX a doppio buffer non disponibile");
    Window root = RootWindow(display, vi->screen);
    XSetWindowAttributes wa = {0};
    wa.colormap = XCreateColormap(display, root, vi->visual, AllocNone);
    Window win = XCreateWindow(display, root, 0, 0, WIDTH, HEIGHT, 0, vi->depth,
                               InputOutput, vi->visual, CWColormap, &wa);
    GLXContext ctx = glXCreateContext(display, vi, NULL, True);
    if (!ctx) return fail("creazione del contesto GLX fallita");
    XMapWindow(display, win);
    XSync(display, False);
    if (!glXMakeCurrent(display, win, ctx)) return fail("attivazione GLX fallita");
    const char *renderer = (const char *) glGetString(GL_RENDERER);
    if (!renderer || strncmp(renderer, "llvmpipe", 8) ||
        (renderer[8] && renderer[8] != ' '))
        return fail("il renderer attivo non e' llvmpipe");

    /* Validate actual geometry and clear colour before timing swaps. */
    GLubyte centre[4] = {0}, corner[4] = {255, 255, 255, 255};
    glViewport(0, 0, WIDTH, HEIGHT);
    glClearColor(0, 0, 0, 1);
    glDrawBuffer(GL_BACK);
    glReadBuffer(GL_BACK);
    draw();
    glReadPixels(WIDTH/2, HEIGHT/2, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, centre);
    glReadPixels(1, 1, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, corner);
    if (glGetError() != GL_NO_ERROR || centre[0] || centre[1] != 255 || centre[2] ||
        corner[0] || corner[1] || corner[2])
        return fail("verifica dei pixel fallita");
    glXSwapBuffers(display, win);
    glFinish();
    struct timespec start, end;
    if (clock_gettime(CLOCK_MONOTONIC, &start)) return fail("timer non disponibile");
    for (int i = 0; i < FRAMES; ++i) {
        draw();
        glXSwapBuffers(display, win);
    }
    glFinish();
    XSync(display, False);
    if (clock_gettime(CLOCK_MONOTONIC, &end) || glGetError() != GL_NO_ERROR)
        return fail("misura dei fotogrammi fallita");
    long long ms = ((end.tv_sec - start.tv_sec) * 1000000000LL +
                    end.tv_nsec - start.tv_nsec + 500000LL) / 1000000LL;
    glXMakeCurrent(display, None, NULL);
    glXDestroyContext(display, ctx);
    XDestroyWindow(display, win);
    XFreeColormap(display, wa.colormap);
    XFree(vi);
    XCloseDisplay(display);
    printf("{\"ok\":true,\"probe\":\"glx32\",\"arch_bits\":32,\"renderer\":\"llvmpipe\","
           "\"width\":%d,\"height\":%d,\"readback\":true,\"frames\":%d,\"elapsed_ms\":%lld}\n",
           WIDTH, HEIGHT, FRAMES, ms);
    return 0;
}
