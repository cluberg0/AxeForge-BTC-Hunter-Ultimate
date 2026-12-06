import SwiftUI
import RealityKit

enum ScanTheme {
    static let mint=Color(red:0.53,green:0.96,blue:0.69)
    static let ink=Color(red:0.035,green:0.064,blue:0.062)
    static let panel=Color(red:0.071,green:0.112,blue:0.104)
    static let muted=Color(red:0.65,green:0.72,blue:0.69)
    static let divider=Color.white.opacity(0.10)
}
struct ARSurface: UIViewRepresentable {
    let manager:ARMeshManager
    func makeUIView(context:Context)->ARView {
        let v=ARView(frame:.zero,cameraMode:.ar,automaticallyConfigureSession:false)
        manager.attach(v);return v
    }
    func updateUIView(_ uiView:ARView,context:Context){}
}
struct ScannerView: View {
    @ObservedObject var manager:ARMeshManager
    let onFinish:(PassoCapture)->Void
    @State private var showSettings=false
    @State private var confirmReplace=false

    var body:some View {
        ZStack {
            if manager.supported { ARSurface(manager:manager).ignoresSafeArea() }
            else {ScanTheme.ink.ignoresSafeArea()}
            LinearGradient(stops:[.init(color:.black.opacity(0.68),location:0),
                                  .init(color:.clear,location:0.32),
                                  .init(color:.clear,location:0.60),
                                  .init(color:.black.opacity(0.81),location:1)],startPoint:.top,endPoint:.bottom)
                .ignoresSafeArea().allowsHitTesting(false)
            if manager.hasBox && manager.showOverlay {coverageOverlay}
            if manager.running {targetOverlay}
            VStack(spacing:0) {
                header
                if manager.hasBox {
                    captureStatus
                }
                Spacer(minLength:10)
                if !manager.supported {
                    Label("Для сканирования нужен iPhone или iPad с LiDAR.",systemImage:"exclamationmark.circle")
                        .font(.callout).padding(14).background(ScanTheme.ink.opacity(0.90),in:RoundedRectangle(cornerRadius:18))
                } else {
                    actions
                }
            }.padding(.horizontal,16).padding(.top,5).padding(.bottom,6)
        }
        .alert("Начать заново?",isPresented:$confirmReplace) {
            Button("Отмена",role:.cancel){}
            Button("Сбросить скан",role:.destructive){manager.reset()}
        } message:{Text("Данные текущего незавершённого скана будут удалены.")}
        .sheet(isPresented:$showSettings){settings}
    }

    private var header:some View {
        HStack(spacing:10) {
            Image(systemName:"viewfinder").font(.system(size:17,weight:.medium))
                .foregroundStyle(ScanTheme.ink).frame(width:36,height:36)
                .background(ScanTheme.mint,in:RoundedRectangle(cornerRadius:12))
            Text("Scan 3D").font(.system(.title3,design:.rounded,weight:.bold))
            Spacer()
            if manager.hasBox {
                icon("arrow.counterclockwise","Заново"){confirmReplace=true}
            }
            icon("slider.horizontal.3","Настройки"){showSettings=true}
        }.foregroundStyle(.white)
    }
    private var captureStatus:some View {
        VStack(spacing:6) {
            HStack(spacing:8) {
                Image(systemName:manager.motionWarning ? "hand.raised.fill" : "circle.fill")
                    .font(.system(size:8)).foregroundStyle(manager.motionWarning ? .orange : ScanTheme.mint)
                Text(manager.motionWarning ? "Медленнее" : "\(manager.sectors.filter{$0}.count) из 24 ракурсов")
                    .lineLimit(1)
                Spacer(minLength:4)
                if let d=manager.depthDistance {
                    Text(String(format:"%.0f см",Double(d)*100)).monospacedDigit()
                }
            }.font(.caption.weight(.semibold))
            HStack(spacing:3) {
                ForEach(0..<24,id:\.self){ n in
                    Capsule().fill(manager.sectors[n] ? ScanTheme.mint : .white.opacity(0.21)).frame(height:3.5)
                }
            }.accessibilityHidden(true)
        }
        .padding(11).foregroundStyle(.white)
        .background(ScanTheme.ink.opacity(0.78),in:RoundedRectangle(cornerRadius:15)).padding(.top,8)
    }
    private var coverageOverlay:some View {
        Canvas { context,size in
            var halo=Path(), dots=Path()
            for p in manager.screenDots {
                let x=p.x*size.width,y=p.y*size.height
                halo.addEllipse(in:CGRect(x:x-3.4,y:y-3.4,width:6.8,height:6.8))
                dots.addEllipse(in:CGRect(x:x-2.1,y:y-2.1,width:4.2,height:4.2))
            }
            context.fill(halo,with:.color(.black.opacity(0.68)))
            context.fill(dots,with:.color(ScanTheme.mint.opacity(0.92)))
        }.ignoresSafeArea().allowsHitTesting(false).accessibilityHidden(true)
    }
    private var targetOverlay:some View {
        ZStack {
            if !manager.hasBox {
                GeometryReader { g in
                    let w=g.size.width,h=g.size.height,l=min(w,h)*0.16
                    Path { p in
                        p.move(to:CGPoint(x:0,y:l));p.addLine(to:CGPoint(x:0,y:0));p.addLine(to:CGPoint(x:l,y:0))
                        p.move(to:CGPoint(x:w-l,y:0));p.addLine(to:CGPoint(x:w,y:0));p.addLine(to:CGPoint(x:w,y:l))
                        p.move(to:CGPoint(x:0,y:h-l));p.addLine(to:CGPoint(x:0,y:h));p.addLine(to:CGPoint(x:l,y:h))
                        p.move(to:CGPoint(x:w-l,y:h));p.addLine(to:CGPoint(x:w,y:h));p.addLine(to:CGPoint(x:w,y:h-l))
                    }.stroke(.white.opacity(0.95),style:StrokeStyle(lineWidth:2.5,lineCap:.round,lineJoin:.round)).padding(2)
                }.frame(width:200,height:234)
            }
            Image(systemName:"plus").font(.system(size:18,weight:.light))
                .foregroundStyle(.white).shadow(color:.black,radius:3)
        }.allowsHitTesting(false).accessibilityHidden(true)
    }

    private var actions:some View {
        VStack(spacing:11) {
            Text(manager.error ?? (manager.hasBox ? manager.hint : startHint))
                .font(.footnote.weight(.medium)).multilineTextAlignment(.center)
                .foregroundStyle(manager.error == nil ? .white : Color.orange)
                .padding(.horizontal,7).frame(maxWidth:.infinity).fixedSize(horizontal:false,vertical:true)
            if manager.hasBox {
                HStack(spacing:16) {
                    actionIcon(manager.showOverlay ? "viewfinder.circle" : "eye.slash","Точки"){manager.showOverlay.toggle()}
                    Spacer(minLength:0)
                    actionIcon(manager.running ? "pause.fill":"play.fill",manager.running ? "Пауза":"Дальше") {
                        if manager.running {manager.pause()} else {manager.start()}
                    }
                    Spacer(minLength:0)
                    actionIcon(manager.photoBusy ? "hourglass" : "camera","Фото \(manager.features.count)") {
                        manager.captureFeature()
                    }.disabled(!manager.running || manager.photoBusy || manager.motionWarning || manager.features.count>=6)
                }.padding(.horizontal,4)
                primary("Готово",symbol:"checkmark") {if let m=manager.finish(){onFinish(m)}}
                    .disabled(manager.faceCount==0 || manager.photoBusy)
            } else {
                Picker("Режим",selection:$manager.mode) {
                    Text("Предмет").tag(PassoScanMode.object)
                    Text("Поверхность").tag(PassoScanMode.overview)
                    Text("Деталь").tag(PassoScanMode.detail)
                }.pickerStyle(.segmented).onChange(of:manager.mode){ mode in
                    manager.boxSize=mode == .overview ? 1.2 : 0.35
                    manager.clearTable()
                }
                if manager.mode == .object, manager.running {
                    HStack(spacing:10) {
                        Button {
                            if manager.tableY == nil {manager.markObjectSupport()} else {manager.clearTable()}
                        } label:{
                            Label(manager.tableY == nil ? "Отметить опору" : "Опора отмечена",
                                  systemImage:manager.tableY == nil ? "line.3.horizontal" : "checkmark.circle")
                        }
                        Spacer(minLength:0)
                        Button {manager.autoPhotos.toggle()} label: {
                            Label("Автофото",systemImage:manager.autoPhotos ? "camera.fill" : "camera")
                                .foregroundStyle(manager.autoPhotos ? ScanTheme.mint : .white)
                        }
                    }.font(.caption.weight(.medium)).buttonStyle(.borderless).tint(.white)
                }
                primary(manager.running ? "Сканировать" : "Открыть камеру",symbol:"viewfinder") {
                    if manager.running {manager.setBox()} else {manager.start()}
                }
            }
        }.padding(14).foregroundStyle(.white)
            .background(ScanTheme.ink.opacity(0.89),in:RoundedRectangle(cornerRadius:24))
            .overlay {RoundedRectangle(cornerRadius:24).strokeBorder(ScanTheme.divider)}
    }
    private var startHint:String {
        if !manager.running {return "Камера и LiDAR. Скан остаётся на телефоне."}
        if manager.mode == .object {
            return manager.tableY == nil ? "Наведи рамку на предмет." : "Теперь наведи рамку на сам предмет."
        }
        return "Наведи рамку на участок, который хочешь снять."
    }
    private func primary(_ title:String,symbol:String,perform:@escaping ()->Void)->some View {
        Button(action:perform) {
            Label(title,systemImage:symbol).font(.system(.headline,design:.rounded,weight:.bold))
                .frame(maxWidth:.infinity,minHeight:50)
                .foregroundStyle(ScanTheme.ink)
                .background(ScanTheme.mint,in:RoundedRectangle(cornerRadius:15))
        }.buttonStyle(.plain)
    }
    private func icon(_ name:String,_ title:String,perform:@escaping ()->Void)->some View {
        Button(action:perform) {
            Image(systemName:name).font(.system(size:16,weight:.semibold))
                .frame(width:36,height:36)
                .background(.black.opacity(0.46),in:Circle())
        }.buttonStyle(.plain).accessibilityLabel(title)
    }
    private func actionIcon(_ name:String,_ title:String,perform:@escaping ()->Void)->some View {
        Button(action:perform) {
            VStack(spacing:5) {
                Image(systemName:name).font(.system(size:17,weight:.semibold)).frame(width:40,height:39)
                    .background(.white.opacity(0.10),in:RoundedRectangle(cornerRadius:12))
                Text(title).font(.caption2).lineLimit(1)
            }.foregroundStyle(.white).frame(minWidth:52)
        }.buttonStyle(.plain)
    }
    private var settings:some View {
        NavigationStack {
            Form {
                Section("Объект") {
                    TextField("Название скана",text:$manager.objectName)
                    if manager.mode != .object {
                        TextField("Название зоны",text:$manager.part)
                        Toggle("Определять дистанцию автоматически",isOn:$manager.autoDepth)
                        if !manager.autoDepth {
                            Slider(value:$manager.distance,in:0.2...1.5,step:0.05)
                            Text(String(format:"Дистанция: %.2f м",manager.distance))
                        }
                        Slider(value:$manager.boxSize,in:(manager.detail ? 0.15...0.85 : 0.55...2.40),step:0.05)
                        Text(String(format:"Рамка: %.2f м",manager.boxSize))
                    }
                    Toggle("Отсекать распознанные пол и стены",isOn:$manager.omitRoom)
                }.disabled(manager.hasBox)
                Section("Камера") {
                    Toggle("Показывать снятые точки",isOn:$manager.showOverlay)
                    Toggle("Автофото с разных ракурсов",isOn:$manager.autoPhotos)
                }
                Section("Подсказка") {
                    Text("Для мелкого предмета поставь его на свободную поверхность и отметь опору. Обходи предмет медленно. Прозрачные, зеркальные и слишком мелкие детали LiDAR может пропустить.")
                }
            }.navigationTitle("Настройки")
                .toolbar {ToolbarItem(placement:.confirmationAction){Button("Готово"){showSettings=false}}}
        }.tint(ScanTheme.mint)
    }
}
