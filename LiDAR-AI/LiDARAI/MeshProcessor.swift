import Foundation

struct Triangle: Hashable, Sendable {
    var a: Int; var b: Int; var c: Int; var classification: UInt8
    var indices: [Int] { [a,b,c] }
}
struct Bounds: Sendable {
    var min: SIMD3<Float>; var max: SIMD3<Float>
    var size: SIMD3<Float> { max-min }
    var center: SIMD3<Float> { (min+max)/2 }
    func contains(_ p: SIMD3<Float>) -> Bool {
        p.x >= min.x && p.x <= max.x && p.y >= min.y && p.y <= max.y && p.z >= min.z && p.z <= max.z
    }
}
struct ScanMesh: Sendable {
    var vertices: [SIMD3<Float>] = []
    var normals: [SIMD3<Float>] = []
    var faces: [Triangle] = []
    var bounds: Bounds? {
        guard let p = vertices.first else { return nil }
        var lo=p, hi=p
        for v in vertices { for i in 0..<3 { lo[i]=Swift.min(lo[i],v[i]); hi[i]=Swift.max(hi[i],v[i]) } }
        return Bounds(min:lo,max:hi)
    }
    mutating func append(_ m: ScanMesh) {
        let offset=vertices.count
        vertices += m.vertices; normals += m.normals
        faces += m.faces.map { Triangle(a:$0.a+offset,b:$0.b+offset,c:$0.c+offset,classification:$0.classification) }
    }
    func cropped(to box: Bounds, omitRoom: Bool) -> ScanMesh {
        var m=self
        m.faces=faces.filter { f in
            (!omitRoom || ![UInt8(1),2,3].contains(f.classification)) && f.indices.allSatisfy { box.contains(vertices[$0]) }
        }
        return m.compact()
    }
    func compact() -> ScanMesh {
        var out=ScanMesh(), remap=[Int:Int]()
        for f in faces {
            var ids=[Int]()
            for i in f.indices {
                if let j=remap[i] { ids.append(j) } else {
                    let j=out.vertices.count; remap[i]=j; ids.append(j)
                    out.vertices.append(vertices[i]); out.normals.append(i<normals.count ? normals[i] : .zero)
                }
            }
            out.faces.append(Triangle(a:ids[0],b:ids[1],c:ids[2],classification:f.classification))
        }
        return out
    }
    func centeredMM() -> ScanMesh {
        guard let b=bounds else { return self }
        var m=self; m.vertices=vertices.map { ($0-b.center)*1000 }; return m
    }
}
private struct Cell: Hashable { let x:Int; let y:Int; let z:Int }
private struct FaceKey: Hashable {
    let a:Int; let b:Int; let c:Int
    init(_ a:Int,_ b:Int,_ c:Int) { let s=[a,b,c].sorted(); self.a=s[0]; self.b=s[1]; self.c=s[2] }
}
private struct Accum { var p=SIMD3<Float>.zero; var n=SIMD3<Float>.zero; var count:Float=0 }
enum MeshProcessor {
    static func visibleDepth(saved:Float,live:Float)->Bool {
        saved.isFinite && live.isFinite && live>0 && saved>0 && abs(saved-live)<0.040
    }
    static func cross(_ a:SIMD3<Float>,_ b:SIMD3<Float>) -> SIMD3<Float> {
        SIMD3(a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x)
    }
    static func length2(_ a:SIMD3<Float>) -> Float { a.x*a.x+a.y*a.y+a.z*a.z }
    static func normalized(_ a:SIMD3<Float>) -> SIMD3<Float> { let l=sqrt(length2(a)); return l>0 ? a/l : .zero }
    static func cluster(_ mesh:ScanMesh, cell:Float) -> ScanMesh {
        guard let b=mesh.bounds, cell>0 else { return mesh }
        var lookup=[Cell:Int](), sums=[Accum](), map=[Int]()
        map.reserveCapacity(mesh.vertices.count)
        for (i,p) in mesh.vertices.enumerated() {
            let q=(p-b.min)/cell
            let key=Cell(x:Int(floor(q.x)),y:Int(floor(q.y)),z:Int(floor(q.z)))
            let j:Int
            if let old=lookup[key] { j=old } else { j=sums.count; lookup[key]=j; sums.append(Accum()) }
            sums[j].p += p; if i<mesh.normals.count { sums[j].n += mesh.normals[i] }; sums[j].count += 1; map.append(j)
        }
        var out=ScanMesh(vertices:sums.map{$0.p/$0.count},normals:sums.map{normalized($0.n)},faces:[])
        var seen=Set<FaceKey>()
        for f in mesh.faces {
            let a=map[f.a], b=map[f.b], c=map[f.c]
            guard a != b, b != c, a != c, length2(cross(out.vertices[b]-out.vertices[a],out.vertices[c]-out.vertices[a])) > 1e-12 else { continue }
            if seen.insert(FaceKey(a,b,c)).inserted { out.faces.append(Triangle(a:a,b:b,c:c,classification:f.classification)) }
        }
        return out.compact()
    }
    static func simplify(_ source:ScanMesh, target:Int) -> ScanMesh {
        let goal=max(1,target)
        guard source.faces.count>goal, let box=source.bounds else { return source.compact() }
        let extent=max(box.size.x,max(box.size.y,box.size.z))
        guard extent>0 else { return ScanMesh() }
        var low=extent/4096, high=extent*1.01, best:ScanMesh?=nil
        for _ in 0..<19 {
            if Task.isCancelled { return best ?? ScanMesh() }
            let mid=(low+high)/2, m=cluster(source,cell:mid)
            if m.faces.count>goal { low=mid } else {
                high=mid
                if !m.faces.isEmpty && m.faces.count>(best?.faces.count ?? 0) { best=m }
            }
        }
        if let best=best { return best }
        let sorted=source.faces.sorted { l,r in
            let p=(source.vertices[l.a]+source.vertices[l.b]+source.vertices[l.c])/3
            let q=(source.vertices[r.a]+source.vertices[r.b]+source.vertices[r.c])/3
            if p.x != q.x { return p.x<q.x }; if p.y != q.y { return p.y<q.y }; return p.z<q.z
        }
        var result=source; result.faces=(0..<goal).map { sorted[$0*sorted.count/goal] }; return result.compact()
    }
    static func roundedForOBJ(_ mesh:ScanMesh) -> ScanMesh {
        var m=mesh
        m.vertices=mesh.vertices.map { p in SIMD3((p.x*10).rounded()/10,(p.y*10).rounded()/10,(p.z*10).rounded()/10) }
        var seen=Set<FaceKey>()
        m.faces=m.faces.filter { f in
            length2(cross(m.vertices[f.b]-m.vertices[f.a],m.vertices[f.c]-m.vertices[f.a]))>0 && seen.insert(FaceKey(f.a,f.b,f.c)).inserted
        }
        return m.compact()
    }
    static func className(_ n:UInt8) -> String {
        switch n { case 1:return "wall"; case 2:return "floor"; case 3:return "ceiling"; case 4:return "table"; case 5:return "seat"; case 6:return "window"; case 7:return "door"; default:return "unclassified" }
    }
    static func number(_ x:Float) -> String { String(format:"%.1f",locale:Locale(identifier:"en_US_POSIX"),Double(x == 0 ? 0 : x)) }
    static func dimensions(_ b:Bounds?) -> String { guard let s=b?.size else {return "0.0 x 0.0 x 0.0"}; return [s.x,s.y,s.z].map(number).joined(separator:" x ") }
    static func obj(_ m:ScanMesh, original:Bounds?) -> String {
        var counts=[UInt8:Int](); for f in m.faces { counts[f.classification,default:0]+=1 }
        let classes=counts.keys.sorted().map { "\(className($0))=\(counts[$0]!)" }.joined(separator:", ")
        var lines=["# LiDAR AI OBJ | units: mm | Y up | centered AABB", "# exported_bbox_xyz_mm: \(dimensions(m.bounds))", "# raw_scan_bbox_xyz_mm: \(dimensions(original))", "# vertices: \(m.vertices.count) | triangles: \(m.faces.count)", "# ARKit face classes: \(classes)", "# Approximate sensor geometry; not metrology; open surfaces possible."]
        lines += m.vertices.map { "v \(number($0.x)) \(number($0.y)) \(number($0.z))" }
        lines += m.faces.map { "f \($0.a+1) \($0.b+1) \($0.c+1)" }
        return lines.joined(separator:"\n")+"\n"
    }
    static func prompt(_ obj:String) -> String {
        "Вот 3D-скан объекта в Wavefront OBJ. Единицы: мм, Y вверх. Определи геометрию, оцени габариты, отверстия, плоскости и симметрию. Отметь шум, пропуски и неопределенность. Не выдумывай невидимые поверхности. Предложи исправленный OBJ или параметрический OpenSCAD-код с размерами и допущениями.\n\n"+obj
    }
}

struct ScanFeature: Codable, Sendable, Identifiable {
    let id: UUID
    var label: String
    var kind: String
    var measuredMM: Double?
    var notes: String
    let pointApproxMM: [Float]?
    let photo: String?
    let photoPixels: [Int]?
    let cameraImageResolution: [Int]?
    let cameraIntrinsicsColumns: [Float]?
    let cameraToWorldColumnsMeters: [Float]?
    let highResolutionCapture: Bool?
}
struct CapturePhoto: Sendable {
    let name: String
    let compactJPEG: Data
    let fullJPEG: Data?
}
struct PassoCapture: Sendable {
    var mesh: ScanMesh
    var geometryEdited: Bool = false
    let originMM: [Float]
    let part: String
    let mode: String
    let frames: Int
    let skippedMotionFrames: Int
    let cameraHeightRangeCM: [Float]?
    let features: [ScanFeature]
    let photos: [CapturePhoto]
}
enum PassoBundle {
    enum Failure: LocalizedError {
        case empty, tooLarge
        var errorDescription: String? {
            switch self {
            case .empty: return "Нет геометрии для экспорта."
            case .tooLarge: return "Файл слишком большой для загрузки с iPhone. Разделите деталь на несколько зон."
            }
        }
    }
    struct Manifest: Encodable {
        let schema = "passoscan/1"
        let devicePart: String
        let captureMode: String
        let units = "mm"
        let axes = "ARKit right-handed, Y up; no calibrated vehicle axes"
        let originWorldMM: [Float]
        let dimensionsMM: [Float]
        let acceptedFrames: Int
        let skippedMotionFrames: Int
        let cameraHeightRangeCM: [Float]?
        let vertices: Int
        let triangles: Int
        let geometryEdited: Bool
        let mesh = "surface.ply"
        let photos: [String]
        let features: [ScanFeature]
        let warnings = [
            "cameraHeightRangeCM is relative to scan-zone center, not sea level or car height.",
            "Open LiDAR surface, not a watertight printable solid.",
            "Geometry and LiDAR point locations are approximate; holes can be missing or filled.",
            "measuredMM stores a hand-entered caliper/ruler measurement, not a LiDAR estimate.",
            "Photo intrinsics apply to cameraImageResolution; rescale pixel coordinates to the actual file resolution.",
            "Camera matrices are column-major in ARKit world meters. Subtract originWorldMM from world positions converted to mm."
        ]
    }
    static func write(_ scan: PassoCapture, features: [ScanFeature], fullPhotos: Bool) throws -> URL {
        let mesh = scan.mesh
        guard let bounds = mesh.bounds, !mesh.faces.isEmpty else { throw Failure.empty }
        let variants = scan.photos.map { p -> (String,Data) in
            if fullPhotos, let full = p.fullJPEG { return (p.name.replacingOccurrences(of: ".jpg", with: "-full.jpg"), full) }
            return (p.name,p.compactJPEG)
        }
        var entries = [("surface.ply", ply(mesh))]
        let m = Manifest(devicePart:scan.part,captureMode:scan.mode,originWorldMM:scan.originMM,
                         dimensionsMM:[bounds.size.x,bounds.size.y,bounds.size.z],acceptedFrames:scan.frames,skippedMotionFrames:scan.skippedMotionFrames,cameraHeightRangeCM:scan.cameraHeightRangeCM,
                         vertices:mesh.vertices.count,triangles:mesh.faces.count,geometryEdited:scan.geometryEdited,
                         photos:scan.photos.map{$0.name}+variants.map{$0.0}.filter{$0.hasSuffix("-full.jpg")},features:features)
        let encoder=JSONEncoder(); encoder.outputFormatting=[.prettyPrinted,.sortedKeys,.withoutEscapingSlashes]
        entries.append(("measurements.json",try encoder.encode(m)))
        for p in scan.photos { entries.append((p.name,p.compactJPEG)) }
        entries += variants.filter{$0.0.hasSuffix("-full.jpg")}
        let raw=archive(entries)
        if !fullPhotos, raw.count>4_900_000 {throw Failure.tooLarge}
        let dir=FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString,isDirectory:true)
        try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:true)
        let url=dir.appendingPathComponent("PassoScan-"+String(UUID().uuidString.prefix(8))+".zip")
        try raw.write(to:url,options:.atomic)
        return url
    }
    static func ply(_ mesh: ScanMesh) -> Data {
        let h="ply\nformat binary_little_endian 1.0\ncomment units millimetres\nelement vertex \(mesh.vertices.count)\nproperty float x\nproperty float y\nproperty float z\nelement face \(mesh.faces.count)\nproperty list uchar int vertex_indices\nproperty uchar arkit_class\nend_header\n"
        var out=Data(h.utf8); out.reserveCapacity(out.count+12*mesh.vertices.count+14*mesh.faces.count)
        for p in mesh.vertices {out.le(p.x.bitPattern);out.le(p.y.bitPattern);out.le(p.z.bitPattern)}
        for f in mesh.faces {out.append(3);out.le(UInt32(f.a));out.le(UInt32(f.b));out.le(UInt32(f.c));out.append(f.classification)}
        return out
    }
    private static let crcTable: [UInt32] = (0..<256).map { i in
        var v=UInt32(i)
        for _ in 0..<8 {v=(v & 1 != 0) ? (v >> 1) ^ 0xedb88320 : v >> 1}
        return v
    }
    static func archive(_ entries: [(String, Data)]) -> Data {
        var out=Data(), directory=Data()
        for (name,bytes) in entries {
            let path=Data(name.utf8), size=UInt32(bytes.count), offset=UInt32(out.count)
            let crc = ~bytes.reduce(UInt32.max) { ($0 >> 8) ^ crcTable[Int(($0 ^ UInt32($1)) & 255)] }
            out.le(UInt32(0x04034b50)); out.le(UInt16(20)); out.le(UInt16(0x0800)); out.le(UInt16(0))
            out.le(UInt16(0)); out.le(UInt16(33)); out.le(crc); out.le(size); out.le(size)
            out.le(UInt16(path.count));out.le(UInt16(0));out.append(path);out.append(bytes)
            directory.le(UInt32(0x02014b50));directory.le(UInt16(20));directory.le(UInt16(20))
            directory.le(UInt16(0x0800));directory.le(UInt16(0));directory.le(UInt16(0));directory.le(UInt16(33))
            directory.le(crc);directory.le(size);directory.le(size);directory.le(UInt16(path.count))
            directory.le(UInt16(0));directory.le(UInt16(0));directory.le(UInt16(0));directory.le(UInt16(0));directory.le(UInt32(0))
            directory.le(offset);directory.append(path)
        }
        let offset=UInt32(out.count);out.append(directory)
        out.le(UInt32(0x06054b50));out.le(UInt16(0));out.le(UInt16(0));out.le(UInt16(entries.count));out.le(UInt16(entries.count))
        out.le(UInt32(directory.count));out.le(offset);out.le(UInt16(0))
        return out
    }
}
private extension Data {
    mutating func le<T: FixedWidthInteger>(_ value: T) {
        var v=value.littleEndian
        Swift.withUnsafeBytes(of:&v){append(contentsOf:$0)}
    }
}

enum PassoScanMode: String, Hashable {
    case object, overview, detail, tabletop
}

// A gravity-aligned region anchored to an explicitly selected support surface.
struct TabletopCrop {
    let center: SIMD3<Float>
    let front: SIMD3<Float>
    let halfWidth: Float
    let halfDepth: Float
    let floor: Float
    let ceiling: Float
    init(surface: SIMD3<Float>, forward: SIMD3<Float>, tableY: Float, width: Float, depth: Float, height: Float) {
        let axis=MeshProcessor.normalized(SIMD3<Float>(forward.x,0,forward.z))
        front=MeshProcessor.length2(axis)>0.5 ? axis : SIMD3<Float>(0,0,1)
        center=SIMD3<Float>(surface.x,tableY+height/2,surface.z)+front*(depth/2)
        halfWidth=width/2+0.025
        halfDepth=depth/2+0.025
        floor=tableY+0.010
        ceiling=tableY+height+0.035
    }
    func contains(_ p:SIMD3<Float>) -> Bool {
        guard p.y>=floor,p.y<=ceiling else{return false}
        let dx=p.x-center.x,dz=p.z-center.z
        return abs(dx*front.z-dz*front.x)<=halfWidth && abs(dx*front.x+dz*front.z)<=halfDepth
    }
    var bounds:Bounds {
        let x=abs(front.z)*halfWidth+abs(front.x)*halfDepth
        let z=abs(front.x)*halfWidth+abs(front.z)*halfDepth
        return Bounds(min:SIMD3(center.x-x,floor,center.z-z),max:SIMD3(center.x+x,ceiling,center.z+z))
    }
}

extension MeshProcessor {
    // Depth-connected foreground around the aiming point, never the whole frame.
    static func seedRegion(_ values:[Float],width:Int,height:Int,x:Int,y:Int,depth:Float)->[Int] {
        guard width>4,height>4,values.count==width*height,depth.isFinite,
              x>=0,x<width,y>=0,y<height else{return []}
        let x0=max(0,x-width/4),x1=min(width-1,x+width/4)
        let y0=max(0,y-height/3),y1=min(height-1,y+height/3)
        var seed:Int?,best=Float.greatestFiniteMagnitude
        for j in max(y-3,y0)...min(y+3,y1) {for i in max(x-3,x0)...min(x+3,x1) {
            let index=j*width+i,z=values[index],error=abs(z-depth)
            if z.isFinite,z>0.12,error<0.07,error<best {best=error;seed=index}
        }}
        guard let first=seed else{return []}
        var visited=Array(repeating:false,count:values.count), result=[first], head=0
        visited[first]=true
        let jump=0.019+min(depth,1.3)*0.018
        while head<result.count {
            let n=result[head],a=n%width,b=n/width
            head+=1
            for (i,j) in [(a-1,b),(a+1,b),(a,b-1),(a,b+1)] {
                guard i>=x0,i<=x1,j>=y0,j<=y1 else{continue}
                let k=j*width+i,z=values[k]
                if !visited[k],z.isFinite,z>0.12,abs(z-depth)<0.18,abs(z-values[n])<jump {
                    visited[k]=true;result.append(k)
                }
            }
        }
        return result
    }

    static func trim(_ source:ScanMesh, fractions:[Double], noise:Int)->ScanMesh {
        guard let b=source.bounds, fractions.count==6 else{return source}
        let s=b.size
        let lo=b.min+SIMD3(Float(fractions[0])*s.x,Float(fractions[2])*s.y,Float(fractions[4])*s.z)
        let hi=b.max-SIMD3(Float(fractions[1])*s.x,Float(fractions[3])*s.y,Float(fractions[5])*s.z)
        if fractions.allSatisfy({$0==0}) && noise<=1 {return source}
        var m=fractions.allSatisfy({$0==0}) ? source : source.cropped(to:Bounds(min:lo,max:hi),omitRoom:false)
        guard noise>1,!m.faces.isEmpty else{return m}
        var parent=Array(m.vertices.indices), sizes=Array(repeating:0,count:parent.count)
        func root(_ vertex:Int)->Int {
            var i=vertex
            while i != parent[i] {parent[i]=parent[parent[i]];i=parent[i]}
            return i
        }
        for f in m.faces {
            let a=root(f.a), b=root(f.b), c=root(f.c)
            if b != a {parent[b]=a}
            if c != a {parent[c]=a}
        }
        for f in m.faces {sizes[root(f.a)]+=1}
        let floor=min(noise,sizes.max() ?? noise)
        m.faces=m.faces.filter{sizes[root($0.a)]>=floor}
        return m.compact()
    }
}
