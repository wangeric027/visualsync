"""Private decoder worker. Keep PyAV and OpenCV native libraries in separate processes."""
import struct
import sys

HEADER=struct.Struct('>qiiii')


def main():
    import av
    pixel_format = sys.argv[2] if len(sys.argv)>2 else "gray"
    if pixel_format not in ("gray", "bgr24"):
        raise ValueError("Unsupported decode pixel format")
    with av.open(sys.argv[1], options={'protocol_whitelist':'file'}) as container:
        if not container.streams.video:
            raise ValueError('Input has no video stream')
        stream=container.streams.video[0]
        stream.codec_context.thread_count=1
        for frame in container.decode(stream):
            if frame.pts is None or frame.time_base is None:
                raise ValueError('Video frame lacks a source presentation timestamp')
            scale=min(1,640/max(frame.width,frame.height))
            width,height=max(1,round(frame.width*scale)),max(1,round(frame.height*scale))
            image=frame.reformat(width=width,height=height,format=pixel_format).to_ndarray()
            sys.stdout.buffer.write(HEADER.pack(frame.pts,frame.time_base.numerator,frame.time_base.denominator,width,height))
            sys.stdout.buffer.write(image.tobytes())
            sys.stdout.buffer.flush()


if __name__=='__main__':
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        print(f'Video decoding failed: {exc}',file=sys.stderr)
        sys.exit(2)
