using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using csDriverOEMPA;
namespace TpacBridge {
 public sealed class Frame {
  public byte[] Data;
  public int Cycle, SampleCount, Format;
  public uint SequenceLow, SequenceHigh, TimeLow, TimeHigh;
  public bool SaturationFlag;
 }
 // Direct managed callback, following OEMPAFormExample.InitDialog.
 // No native FIFO is allocated in this mode. Copy while pointers are valid.
 public sealed class Capture {
  private readonly object sync = new object();
  private readonly Queue<Frame> queue = new Queue<Frame>();
  private readonly TypeAcquisitionAscan_0x00010103 handler;
  private readonly TypeAcquisitionAscan_0x00020203 handler2;
  private bool armed;
  private int expected, format, cycles;
  private int calls1, calls2;
  private string lastHeader = "none";
  public string LastHeader() { lock(sync) { return lastHeader; } }
  private int received, rejected, dropped;
  public Capture(int expectedPoints, int callbackFormat) : this(expectedPoints, callbackFormat, 1) {}
  public unsafe Capture(int expectedPoints, int callbackFormat, int cycleCount) { if (cycleCount<1 || cycleCount>64) throw new ArgumentOutOfRangeException("cycleCount"); cycles=cycleCount; expected=expectedPoints; format=callbackFormat; handler = OnAscan; handler2 = OnAscan2; }
  public bool Attach(csHWDevice hw) {
   return hw.SetAcquisitionParameter(this) && (format==1 ? hw.SetAcquisitionAscan_0x00010103(handler) : hw.SetAcquisitionAscan_0x00020203(handler2));
  }
  public void Arm() { lock(sync) { queue.Clear(); received=0; rejected=0; dropped=0; armed=true; } }
  public void Stop() { lock(sync) { armed=false; } }
  public Frame Pop() { lock(sync) { return queue.Count==0 ? null : queue.Dequeue(); } }
  public int[] Counts() { lock(sync) { return new int[] {received,rejected,dropped,queue.Count,calls1,calls2}; } }
  private unsafe int OnAscan(object parameter, ref csAcqInfoEx info, ref csHeaderStream_0x0001 stream, ref csSubStreamAscan_0x0103 h, void* max, void* min, void* sat) {
   lock(sync) {
    calls1++;
    if (!armed) return 0;
    received++;
    lastHeader = "V1 count="+h.dataCount+" size="+h.dataSize+" signed="+h.sign+" cycle="+h.cycle+" error="+h.error;
    try {
     if (h.error || !h.sign || h.dataSize!=1 || h.cycle>=cycles || (h.dataCount!=expected && h.dataCount!=expected+1) || max==null) { rejected++; return 0; }
     if (queue.Count>=512) { dropped++; return 0; }
     byte[] data=new byte[h.dataCount]; Marshal.Copy((IntPtr)max,data,0,data.Length);
     queue.Enqueue(new Frame { Data=data, Format=1, Cycle=h.cycle, SampleCount=h.dataCount, SequenceLow=h.seqLow, SequenceHigh=h.seqHigh, TimeLow=h.timeStampLow, TimeHigh=h.timeStampHigh, SaturationFlag=h.sat });
    } catch (Exception) { rejected++; }
   }
   return 0;
  }
  private unsafe int OnAscan2(object parameter, ref csHeaderStream_0x0002 stream, ref csSubStreamAscan_0x0203 h, void* max, void* min, void* sat) {
   lock(sync) {
    calls2++;
    if (!armed) return 0;
    received++;
    lastHeader = "V2 count="+h.dataCount+" size="+h.dataSize+" signed="+h.sign+" cycle="+h.cycle+" error="+h.error;
    try {
     if (h.error || !h.sign || h.dataSize!=1 || h.cycle>=cycles || (h.dataCount!=expected && h.dataCount!=expected+1) || max==null) { rejected++; return 0; }
     if (queue.Count>=512) { dropped++; return 0; }
     byte[] data=new byte[h.dataCount]; Marshal.Copy((IntPtr)max,data,0,data.Length);
     queue.Enqueue(new Frame { Data=data, Format=2, Cycle=h.cycle, SampleCount=h.dataCount, SequenceLow=h.seqLow, SequenceHigh=h.seqHigh, TimeLow=h.timeStampLow, TimeHigh=h.timeStampHigh, SaturationFlag=h.sat });
    } catch (Exception) { rejected++; }
   }
   return 0;
  }
 }
 public static class Voltage {
  public static unsafe int[] Read(csHWDeviceOEMPA hw, bool bipolar) {
   int p=0,n=0;
   if (bipolar) { if (!hw.GetHighVoltageBipolar(&p,&n)) throw new InvalidOperationException("Bipolar voltage readback failed"); return new int[]{p,n}; }
   if (!hw.GetHighVoltage(&n)) throw new InvalidOperationException("Unipolar voltage readback failed"); return new int[]{n};
  }
 }
}

namespace TpacBridge {
 // Native FMC V1 callback carries explicit FMC index in csAcqInfoEx.
 public sealed class FmcCapture {
  private readonly object sync=new object();
  private readonly Queue<Frame> queue=new Queue<Frame>();
  private readonly TypeAcquisitionAscan_0x00010103 handler;
  private readonly int points,cycles,receivers;
  private bool armed; private int received,rejected,dropped;
  private string last="none";
  public unsafe FmcCapture(int n,int tx,int rx) {points=n;cycles=tx;receivers=rx;handler=OnData;}
  public bool Attach(csHWDevice hw) {return hw.SetAcquisitionParameter(this) && hw.SetAcquisitionAscan_0x00010103(handler);}
  public void Arm(){lock(sync){queue.Clear();received=rejected=dropped=0;armed=true;}}
  public void Stop(){lock(sync){armed=false;}}
  public int[] Counts(){lock(sync){return new int[]{received,rejected,dropped,queue.Count};}}
  public string LastHeader(){lock(sync){return last;}}
  private unsafe int OnData(object p,ref csAcqInfoEx info,ref csHeaderStream_0x0001 stream,ref csSubStreamAscan_0x0103 h,void* max,void* min,void* sat){
   lock(sync){if(!armed)return 0;received++;
    last="FMC="+info.bFullMatrixCapture+" cycle="+h.cycle+" element="+info.lFMCElementIndex+" samples="+h.dataCount;
    try {
     if(info.bFullMatrixCapture==0 || h.error || !h.sign || !h.max || h.dataSize!=1 || h.dataCount!=points || h.cycle>=cycles || info.lFMCElementIndex<0 || info.lFMCElementIndex>=receivers || max==null){rejected++;return 0;}
     if(queue.Count>=16384){dropped++;return 0;}
     byte[] data=new byte[points]; Marshal.Copy((IntPtr)max,data,0,points);
     queue.Enqueue(new Frame{Data=data,Cycle=h.cycle,Format=info.lFMCElementIndex,SampleCount=points,SequenceLow=h.seqLow,SequenceHigh=h.seqHigh,TimeLow=h.timeStampLow,TimeHigh=h.timeStampHigh,SaturationFlag=h.sat});
    }catch(Exception){rejected++;}
   }return 0;
  }
  // Batch transfer reduces Python.NET crossings. Little-endian 28-byte header + RF.
  public string Drain(int limit){
   List<Frame> batch=new List<Frame>();lock(sync){while(batch.Count<limit && queue.Count>0)batch.Add(queue.Dequeue());}
   if(batch.Count==0)return "";
   using(var ms=new System.IO.MemoryStream())using(var w=new System.IO.BinaryWriter(ms)){
    foreach(Frame f in batch){w.Write(f.Cycle);w.Write(f.Format);w.Write(((ulong)f.SequenceHigh<<32)|f.SequenceLow);w.Write(((ulong)f.TimeHigh<<32)|f.TimeLow);w.Write(f.SaturationFlag?1:0);w.Write(f.Data);}w.Flush();return Convert.ToBase64String(ms.ToArray());
   }
  }
 }
}
