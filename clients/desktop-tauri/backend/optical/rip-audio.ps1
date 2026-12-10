$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try {
    Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

public static class PcgaAudioDisc
{
    // ntddcdrm.h: READ_TOC_EX (TOC format, LBA addresses) and RAW_READ.
    private const uint ReadToc = 0x24054;
    private const uint ReadRaw = 0x2403e;
    private const int Cdda = 2;
    private const int SectorBytes = 2352;
    private const int SectorsPerRead = 16;

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern SafeFileHandle CreateFile(string name, uint access, uint share,
        IntPtr security, uint disposition, uint flags, IntPtr template);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool DeviceIoControl(SafeFileHandle handle, uint code,
        byte[] input, int inputSize, [Out] byte[] output, int outputSize,
        out int returned, IntPtr overlapped);

    private static int Control(SafeFileHandle drive, uint code, byte[] input, byte[] output, int length)
    {
        int returned;
        if (!DeviceIoControl(drive, code, input, input.Length, output, length, out returned, IntPtr.Zero))
            throw new Win32Exception(Marshal.GetLastWin32Error());
        return returned;
    }

    private static int Sector(byte[] toc, int entry)
    {
        int start = entry + 4;
        return (toc[start] << 24) | (toc[start + 1] << 16) | (toc[start + 2] << 8) | toc[start + 3];
    }

    private static void WriteHeader(BinaryWriter wav, int size)
    {
        wav.Write(Encoding.ASCII.GetBytes("RIFF"));
        wav.Write(36 + size);
        wav.Write(Encoding.ASCII.GetBytes("WAVEfmt "));
        wav.Write(16);
        wav.Write((short)1);
        wav.Write((short)2);
        wav.Write(44100);
        wav.Write(176400);
        wav.Write((short)4);
        wav.Write((short)16);
        wav.Write(Encoding.ASCII.GetBytes("data"));
        wav.Write(size);
    }

    private static void WriteTrack(SafeFileHandle drive, string filename, int start, int end)
    {
        if (start < 0 || end <= start || end > 450000)
            throw new IOException("The drive returned invalid audio track boundaries.");
        byte[] buffer = new byte[SectorsPerRead * SectorBytes];
        byte[] request = new byte[16];
        BitConverter.GetBytes(Cdda).CopyTo(request, 12);
        using (var wav = new BinaryWriter(new FileStream(filename, FileMode.CreateNew)))
        {
            WriteHeader(wav, (end - start) * SectorBytes);
            for (int sector = start; sector < end;)
            {
                int count = Math.Min(SectorsPerRead, end - sector);
                BitConverter.GetBytes(sector * 2048L).CopyTo(request, 0);
                BitConverter.GetBytes(count).CopyTo(request, 8);
                int size = count * SectorBytes;
                int read = Control(drive, ReadRaw, request, buffer, size);
                if (read != size) throw new IOException("The drive returned an incomplete audio sector.");
                wav.Write(buffer, 0, size);
                sector += count;
            }
        }
    }

    public static void Rip(string drive, string directory)
    {
        using (var handle = CreateFile(@"\\.\" + drive, 0x80000000, 3, IntPtr.Zero, 3, 0, IntPtr.Zero))
        {
            if (handle.IsInvalid) throw new Win32Exception(Marshal.GetLastWin32Error());
            byte[] toc = new byte[4 + 100 * 8];
            int returned = Control(handle, ReadToc, new byte[4], toc, toc.Length);
            int size = ((toc[0] << 8) | toc[1]) + 2;
            if (size < 20 || size > returned || size > toc.Length || (size - 4) % 8 != 0 || toc[size - 6] != 0xaa)
                throw new IOException("The drive returned an incomplete CD table of contents.");
            for (int entry = 4; entry < size - 8; entry += 8)
            {
                if ((toc[entry + 1] & 4) != 0)
                    throw new IOException("Audio CD mode requires a disc with audio tracks only.");
                if (toc[entry + 2] < 1 || toc[entry + 2] > 99)
                    throw new IOException("The drive returned an invalid audio track number.");
            }
            for (int entry = 4; entry < size - 8; entry += 8)
            {
                string name = "track" + toc[entry + 2].ToString("D2") + ".wav";
                WriteTrack(handle, Path.Combine(directory, name), Sector(toc, entry), Sector(toc, entry + 8));
            }
        }
    }
}
'@
    if ($env:PCGA_OPTICAL_DRIVE -notmatch '^[A-Z]:$') { throw 'Invalid optical drive.' }
    [PcgaAudioDisc]::Rip($env:PCGA_OPTICAL_DRIVE, $env:PCGA_OPTICAL_OUTPUT)
} catch {
    [Console]::Error.WriteLine($_.Exception.GetBaseException().Message)
    exit 1
}
