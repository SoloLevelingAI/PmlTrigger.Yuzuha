using System;
using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using Microsoft.Win32.SafeHandles;

internal static partial class Program
{
    // Keep the checked file open without share-write or share-delete through hashing and removal.
    sealed class LegacyFile : IDisposable
    {
        readonly FileStream stream;
        readonly string path;
        internal string Identity { get; }

        internal LegacyFile(string fullPath, bool remove)
        {
            path = fullPath;
            const uint Read = 0x80000000, Delete = 0x10000, OpenExisting = 3, OpenReparsePoint = 0x00200000;
            var handle = OpenLegacyFile(path, Read | (remove ? Delete : 0), 1, IntPtr.Zero,
                OpenExisting, OpenReparsePoint, IntPtr.Zero);
            try
            {
                if (handle.IsInvalid) throw new Win32Exception(Marshal.GetLastWin32Error());
                VerifyPath(handle, path);
                if (!LegacyFileInfo(handle, out LegacyHandleInfo attributes))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                const uint DirectoryOrReparsePoint = 0x410;
                if ((attributes.Attributes & DirectoryOrReparsePoint) != 0 || attributes.Links != 1)
                    throw new IOException("Directory, reparse point or alternate hard link.");
                if (!LegacyFileId(handle, 18, out LegacyId id, (uint)Marshal.SizeOf(typeof(LegacyId))))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                Identity = string.Format("{0:x16}:{1:x16}{2:x16}:{3:x8}{4:x8}",
                    id.Volume, id.IdHigh, id.IdLow, attributes.CreatedHigh, attributes.CreatedLow);
                stream = new FileStream(handle, FileAccess.Read);
            }
            catch { handle.Dispose(); throw; }
        }

        internal byte[] ReadBounded(int maxBytes)
        {
            if (stream.Length > maxBytes) throw new IOException("Legacy evidence file exceeds its size limit.");
            stream.Position = 0;
            var buffer = new byte[(int)stream.Length];
            int read = 0;
            while (read < buffer.Length)
            {
                int count = stream.Read(buffer, read, buffer.Length - read);
                if (count == 0) throw new EndOfStreamException();
                read += count;
            }
            return buffer;
        }

        internal string Sha256()
        {
            stream.Position = 0;
            using (var sha = SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
        }

        internal void MarkForRemoval()
        {
            VerifyPath(stream.SafeFileHandle, path);
            byte delete = 1;
            if (!LegacyFileDisposition(stream.SafeFileHandle, 4, ref delete, 1))
                throw new Win32Exception(Marshal.GetLastWin32Error());
        }

        public void Dispose() => stream.Dispose();

        static void VerifyPath(SafeFileHandle handle, string expected)
        {
            var name = new StringBuilder(32768);
            uint length = LegacyFinalPath(handle, name, (uint)name.Capacity, 0);
            if (length == 0) throw new Win32Exception(Marshal.GetLastWin32Error());
            if (length >= name.Capacity || !Same(name.ToString(), @"\\?\" + expected))
                throw new IOException("Opened legacy file resolves to a different path.");
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    struct LegacyHandleInfo
    {
        internal uint Attributes, CreatedLow, CreatedHigh, AccessedLow, AccessedHigh, WrittenLow, WrittenHigh;
        internal uint Volume, FileSizeHigh, FileSizeLow, Links, IndexHigh, IndexLow;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct LegacyId
    {
        internal ulong Volume, IdLow, IdHigh;
    }

    [DllImport("kernel32.dll", EntryPoint = "CreateFileW", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
    static extern SafeFileHandle OpenLegacyFile(string name, uint access, uint sharing, IntPtr security,
        uint disposition, uint flags, IntPtr template);

    [DllImport("kernel32.dll", EntryPoint = "GetFinalPathNameByHandleW", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
    static extern uint LegacyFinalPath(SafeFileHandle handle, StringBuilder name, uint size, uint flags);

    [DllImport("kernel32.dll", EntryPoint = "GetFileInformationByHandle", ExactSpelling = true, SetLastError = true)]
    static extern bool LegacyFileInfo(SafeFileHandle handle, out LegacyHandleInfo info);

    [DllImport("kernel32.dll", EntryPoint = "GetFileInformationByHandleEx", ExactSpelling = true, SetLastError = true)]
    static extern bool LegacyFileId(SafeFileHandle handle, int fileInfoClass, out LegacyId info, uint size);

    [DllImport("kernel32.dll", EntryPoint = "SetFileInformationByHandle", ExactSpelling = true, SetLastError = true)]
    static extern bool LegacyFileDisposition(SafeFileHandle handle, int fileInfoClass, ref byte info, uint size);
}
