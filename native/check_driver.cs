// Offline ABI smoke test for the 32-bit BL2 target on 64-bit Windows.
// Build with /platform:x86 next to the verified x86/bl2_driver.dll.
using System;
using System.Runtime.InteropServices;

static class DriverCheck {
    const string FileName = "bl2_driver.dll";
    const CallingConvention C = CallingConvention.Cdecl;
    [DllImport(FileName, CallingConvention=C)] static extern int bl2_driver_abi();
    [DllImport(FileName, CallingConvention=C)] static extern int bl2_driver_words();
    [DllImport(FileName, CallingConvention=C)] static extern int bl2_open([In,Out] uint[] state, int size);
    [DllImport(FileName, CallingConvention=C)] static extern int bl2_close([In,Out] uint[] state, int size);
    [DllImport(FileName, CallingConvention=C)] static extern int bl2_listen([In,Out] uint[] state, int size, int topic, int phase);
    [DllImport(FileName, CallingConvention=C)] static extern int bl2_forget([In,Out] uint[] state, int size, int ticket);
    [DllImport(FileName, CallingConvention=C)] static extern int bl2_routes([In] uint[] state, int size, int topic, int phase, [Out] uint[] tickets, int capacity);
    [DllImport(FileName, CallingConvention=C)] static extern int bl2_host_changes([In] uint[] prev, [In] uint[] current, int size);

    static int Main() {
        if (IntPtr.Size != 4 || bl2_driver_abi() != 1) return 1;
        int words = bl2_driver_words();
        if (words != 290) return 2;
        uint[] state = new uint[words], tickets = new uint[96];
        if (bl2_open(state, words) != 0) return 3;
        for (int i = 0; i < 48; ++i) {
            int id = bl2_listen(state, words, i+1, i%3);
            if (id != i+1 || bl2_routes(state, words, i+1, i%3, tickets, 96) != 1 ||
                    tickets[0] != id) return 4;
        }
        if (bl2_listen(state, words, 49, 3) != 49 || bl2_listen(state, words, 49, 3) != 0) return 5;
        for (int i = 49; i > 0; --i)
            if (bl2_forget(state, words, i) != 1) return 6;
        uint[] host = {1,0,1,6,6,2,0,0,0,0,0,5,5,5,5,0};
        uint[] full = {6,0,6,6,6,2,0,0,0,0,2,5,5,5,5,0};
        if (bl2_host_changes(null, host, 16) != 1 || bl2_host_changes(host, full, 16) != 6 ||
                bl2_host_changes(full, full, 16) != 0) return 7;
        if (bl2_close(state, words) != 0 || bl2_listen(state, words, 1, 0) != -1) return 8;
        Console.WriteLine("x86 ABI 1 OK, 48 subscriptions, one command, host to full roster, cleanup.");
        return 0;
    }
}
